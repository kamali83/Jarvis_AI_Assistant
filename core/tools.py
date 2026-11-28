"""Typed, allowlisted tool registry and explicit one-time execution approvals."""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import time
from dataclasses import dataclass
from pathlib import Path
from threading import BoundedSemaphore, Lock
from typing import Any, Callable

MAX_TOOLS = 64
MAX_PENDING_APPROVALS = 64
MAX_TOOL_ARGUMENT_BYTES = 16 * 1024
MAX_TOOL_RESULT_BYTES = 16 * 1024
APPROVAL_TTL_S = 600.0
MAX_TOOL_EXECUTIONS = 4
TOOL_ID_RE = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)+$")
RISK_CLASSES = {"read_only", "local_write", "external_write", "destructive", "command"}
PROPERTY_TYPES = {"string", "integer", "number", "boolean", "object", "array"}


class ToolError(ValueError):
    """A tool definition, configuration, or argument is invalid."""


class ToolDisabledError(ToolError):
    """The local user has not enabled this tool in configuration."""


class ApprovalError(ToolError):
    """The required one-time user approval is absent, expired, or invalid."""


class ToolExecutionError(RuntimeError):
    """A tool execution failed; sensitive handler error text is withheld."""


@dataclass(frozen=True)
class ToolDefinition:
    tool_id: str
    name: str
    description: str
    input_schema: dict[str, Any]
    risk_class: str
    capabilities: tuple[str, ...]
    handler: Callable[[dict[str, Any]], dict[str, Any]]
    approval_required: bool = True
    approval_summary: Callable[[dict[str, Any]], str] | None = None
    output_schema: dict[str, Any] | None = None
    workflow_allowed: bool = False


def _validate_schema_node(schema: Any, path: str = "input_schema", depth: int = 0) -> None:
    if depth > 8 or not isinstance(schema, dict) or schema.get("type") not in PROPERTY_TYPES:
        raise ToolError(f"{path} has an unsupported schema")
    if "enum" in schema and not isinstance(schema["enum"], list):
        raise ToolError(f"{path}.enum must be an array")
    for limit_name in ("maxLength", "maxItems", "minItems"):
        if limit_name in schema and (
            isinstance(schema[limit_name], bool)
            or not isinstance(schema[limit_name], int)
            or schema[limit_name] < 0
        ):
            raise ToolError(f"{path}.{limit_name} must be a non-negative integer")
    if schema["type"] == "object":
        properties = schema.get("properties")
        required = schema.get("required", [])
        if not isinstance(properties, dict) or not isinstance(required, list):
            raise ToolError(f"{path} properties/required are invalid")
        if schema.get("additionalProperties", False) is not False:
            raise ToolError(f"{path} must reject additional properties")
        if any(not isinstance(name, str) or name not in properties for name in required):
            raise ToolError(f"{path} required properties must exist")
        for name, child in properties.items():
            if not isinstance(name, str) or not name:
                raise ToolError(f"{path} property names must be non-empty strings")
            _validate_schema_node(child, f"{path}.{name}", depth + 1)
    elif schema["type"] == "array":
        _validate_schema_node(schema.get("items"), f"{path}.items", depth + 1)


def _validate_value(schema: dict[str, Any], value: Any, path: str) -> None:
    expected = schema["type"]
    validators = {
        "string": lambda item: isinstance(item, str),
        "integer": lambda item: isinstance(item, int) and not isinstance(item, bool),
        "number": lambda item: isinstance(item, (int, float)) and not isinstance(item, bool),
        "boolean": lambda item: isinstance(item, bool),
        "object": lambda item: isinstance(item, dict),
        "array": lambda item: isinstance(item, list),
    }
    if not validators[expected](value):
        raise ToolError(f"{path} must be {expected}")
    if "enum" in schema and value not in schema["enum"]:
        raise ToolError(f"{path} is not an allowed value")
    if isinstance(value, str) and "maxLength" in schema and len(value) > schema["maxLength"]:
        raise ToolError(f"{path} exceeds its length limit")
    if expected == "array":
        if len(value) < schema.get("minItems", 0) or len(value) > schema.get("maxItems", 1000):
            raise ToolError(f"{path} has an invalid item count")
        for index, item in enumerate(value):
            _validate_value(schema["items"], item, f"{path}[{index}]")
    if expected == "object":
        properties = schema["properties"]
        required = schema.get("required", [])
        missing = [name for name in required if name not in value]
        unknown = set(value) - set(properties)
        if missing:
            raise ToolError(f"{path} is missing: {', '.join(missing)}")
        if unknown:
            raise ToolError(f"{path} has unsupported fields: {', '.join(sorted(map(str, unknown)))}")
        for name, item in value.items():
            _validate_value(properties[name], item, f"{path}.{name}")


def _validate_schema(schema: Any, name: str = "input_schema") -> dict[str, Any]:
    if not isinstance(schema, dict) or schema.get("type") != "object":
        raise ToolError(f"Tool {name} must describe an object")
    _validate_schema_node(schema, name)
    return json.loads(json.dumps(schema))


def validate_arguments(schema: dict[str, Any], arguments: Any) -> dict[str, Any]:
    if not isinstance(arguments, dict):
        raise ToolError("Tool arguments must be an object")
    try:
        encoded = json.dumps(arguments, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ToolError("Tool arguments must be valid JSON values") from exc
    if len(encoded) > MAX_TOOL_ARGUMENT_BYTES:
        raise ToolError("Tool arguments exceed the size limit")

    _validate_value(schema, arguments, "arguments")
    return json.loads(encoded.decode("utf-8"))


class ToolRegistry:
    """Runtime registry; only trusted code may register handlers."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._tools: dict[str, ToolDefinition] = {}

    def register(self, definition: ToolDefinition) -> None:
        if not isinstance(definition.tool_id, str) or not TOOL_ID_RE.fullmatch(definition.tool_id):
            raise ToolError("tool_id must be a namespaced lower-case identifier")
        if not isinstance(definition.name, str) or not definition.name.strip() or len(definition.name) > 120:
            raise ToolError("Tool name is invalid")
        if (
            not isinstance(definition.description, str)
            or not definition.description.strip()
            or len(definition.description) > 1000
        ):
            raise ToolError("Tool description is invalid")
        if definition.risk_class not in RISK_CLASSES:
            raise ToolError("Tool risk_class is not supported")
        if (
            not isinstance(definition.capabilities, (tuple, list))
            or not definition.capabilities
            or any(not isinstance(item, str) or not item or len(item) > 120 for item in definition.capabilities)
        ):
            raise ToolError("Tools must declare bounded capabilities")
        if not callable(definition.handler):
            raise ToolError("Tool handler must be a trusted callable")
        if definition.risk_class != "read_only" and not callable(definition.approval_summary):
            raise ToolError("Sensitive tools must provide a trusted approval summary builder")
        schema = _validate_schema(definition.input_schema)
        output_schema = _validate_schema(definition.output_schema, "output_schema") if definition.output_schema else None
        safe_definition = ToolDefinition(
            tool_id=definition.tool_id,
            name=definition.name.strip(),
            description=definition.description.strip(),
            input_schema=schema,
            risk_class=definition.risk_class,
            capabilities=tuple(definition.capabilities),
            handler=definition.handler,
            approval_required=bool(definition.approval_required or definition.risk_class != "read_only"),
            approval_summary=definition.approval_summary,
            output_schema=output_schema,
            workflow_allowed=bool(definition.workflow_allowed),
        )
        with self._lock:
            if definition.tool_id in self._tools:
                raise ToolError(f"Tool '{definition.tool_id}' is already registered")
            if len(self._tools) >= MAX_TOOLS:
                raise ToolError("Tool registry capacity reached")
            self._tools[definition.tool_id] = safe_definition

    def get(self, tool_id: str) -> ToolDefinition:
        with self._lock:
            definition = self._tools.get(tool_id)
        if definition is None:
            raise ToolError(f"Unknown tool '{tool_id}'")
        return definition

    def manifest(self, enabled_tools: set[str]) -> dict[str, Any]:
        with self._lock:
            tools = list(self._tools.values())
        return {
            "tools": [
                {
                    "id": tool.tool_id,
                    "name": tool.name,
                    "description": tool.description,
                    "input_schema": tool.input_schema,
                    "output_schema": tool.output_schema,
                    "risk_class": tool.risk_class,
                    "capabilities": list(tool.capabilities),
                    "approval_required": tool.approval_required,
                    "workflow_allowed": tool.workflow_allowed,
                    "enabled": tool.tool_id in enabled_tools,
                }
                for tool in sorted(tools, key=lambda item: item.tool_id)
            ]
        }

    def validate_enabled(self, configured: Any) -> set[str]:
        if configured is None:
            return set()
        if not isinstance(configured, list) or len(configured) > MAX_TOOLS:
            raise ToolError("enabled_tools must be an array of registered tool ids")
        if any(not isinstance(tool_id, str) for tool_id in configured):
            raise ToolError("enabled_tools entries must be strings")
        enabled = set(configured)
        if len(enabled) != len(configured):
            raise ToolError("enabled_tools must not contain duplicate ids")
        with self._lock:
            unknown = enabled - self._tools.keys()
        if unknown:
            raise ToolError(f"Unknown enabled tools: {', '.join(sorted(unknown))}")
        return enabled


class ToolAuditLog:
    """Append minimal tool lifecycle metadata without arguments or result content."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = Lock()

    def append(self, event: str, tool_id: str, approval_id: str, detail: str = "") -> None:
        digest = hashlib.sha256(approval_id.encode("utf-8")).hexdigest()[:16]
        row = {
            "ts": time.time(),
            "event": event,
            "tool_id": tool_id,
            "approval_ref": digest,
            "detail": detail[:80],
        }
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            fd = os.open(self._path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as stream:
                os.fchmod(stream.fileno(), 0o600)
                stream.write(json.dumps(row, separators=(",", ":")) + "\n")


def _public_tool_result(value: Any) -> Any:
    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for key, item in value.items():
            lowered = str(key).lower()
            if any(secret_word in lowered for secret_word in (
                "password", "secret", "token", "api_key", "authorization", "credential"
            )):
                redacted[str(key)] = "[redacted]"
            else:
                redacted[str(key)] = _public_tool_result(item)
        return redacted
    if isinstance(value, list):
        return [_public_tool_result(item) for item in value]
    return value


class ToolApprovalManager:
    """Issue expiring proposals and execute only after explicit approval."""

    def __init__(
        self,
        registry: ToolRegistry,
        audit_log: ToolAuditLog,
        ttl_s: float = APPROVAL_TTL_S,
        clock: Callable[[], float] = time.monotonic,
        max_concurrent: int = MAX_TOOL_EXECUTIONS,
    ) -> None:
        if ttl_s <= 0 or max_concurrent < 1:
            raise ValueError("approval limits must be positive")
        self._registry = registry
        self._audit = audit_log
        self._ttl_s = ttl_s
        self._clock = clock
        self._lock = Lock()
        self._pending: dict[str, tuple[str, dict[str, Any], str, float, str | None]] = {}
        self._slots = BoundedSemaphore(max_concurrent)

    def propose(
        self,
        tool_id: str,
        arguments: Any,
        enabled_tools: set[str],
        context_id: str | None = None,
    ) -> dict[str, Any]:
        if tool_id not in enabled_tools:
            raise ToolDisabledError(f"Tool '{tool_id}' is disabled by the local user")
        tool = self._registry.get(tool_id)
        clean_arguments = validate_arguments(tool.input_schema, arguments)
        if not tool.approval_required:
            raise ToolError("This tool does not use approval proposals")
        try:
            summary = (
                tool.approval_summary(dict(clean_arguments))
                if tool.approval_summary
                else f"Run {tool.name}"
            )
        except Exception as exc:
            raise ToolError("Tool could not create a safe approval summary") from exc
        if (
            not isinstance(summary, str)
            or not summary.strip()
            or len(summary) > 800
            or any(ord(char) < 32 and char not in "\t" for char in summary)
        ):
            raise ToolError("Trusted approval summary builder returned an invalid summary")
        if context_id is not None and (
            not isinstance(context_id, str) or not context_id or len(context_id) > 128
        ):
            raise ToolError("Approval context_id is invalid")
        now = self._clock()
        with self._lock:
            self._pending = {
                key: value for key, value in self._pending.items() if value[3] > now
            }
            if len(self._pending) >= MAX_PENDING_APPROVALS:
                raise ApprovalError("Approval queue is full; finish or wait for a request to expire")
            approval_id = secrets.token_urlsafe(32)
            self._pending[approval_id] = (
                tool_id,
                clean_arguments,
                summary.strip(),
                now + self._ttl_s,
                context_id,
            )
        self._audit.append("proposed", tool_id, approval_id)
        return {
            "approval_id": approval_id,
            "tool_id": tool_id,
            "summary": summary.strip(),
            "risk_class": tool.risk_class,
            "expires_in_seconds": int(self._ttl_s),
            "state": "pending",
        }

    @staticmethod
    def _safe_result(tool: ToolDefinition, result: Any) -> dict[str, Any]:
        if not isinstance(result, dict):
            raise ToolExecutionError("Tool returned a non-object result")
        safe_result = _public_tool_result(result)
        if tool.output_schema is not None:
            safe_result = validate_arguments(tool.output_schema, safe_result)
        result_bytes = json.dumps(safe_result, ensure_ascii=False, allow_nan=False).encode("utf-8")
        if len(result_bytes) > MAX_TOOL_RESULT_BYTES:
            raise ToolExecutionError("Tool result exceeds the size limit")
        return safe_result

    def execute_read_only(
        self,
        tool_id: str,
        arguments: Any,
        enabled_tools: set[str],
    ) -> dict[str, Any]:
        if tool_id not in enabled_tools:
            raise ToolDisabledError(f"Tool '{tool_id}' is disabled by the local user")
        tool = self._registry.get(tool_id)
        if tool.risk_class != "read_only" or tool.approval_required:
            raise ApprovalError("This tool requires an explicit approval proposal")
        clean_arguments = validate_arguments(tool.input_schema, arguments)
        if not self._slots.acquire(blocking=False):
            raise ApprovalError("Tool execution capacity reached; retry shortly")
        run_id = secrets.token_urlsafe(24)
        try:
            self._audit.append("read_only_started", tool_id, run_id)
            try:
                result = self._safe_result(tool, tool.handler(clean_arguments))
            except Exception as exc:
                self._audit.append("read_only_failed", tool_id, run_id, type(exc).__name__)
                if isinstance(exc, ToolExecutionError):
                    raise
                raise ToolExecutionError("Read-only tool execution failed; sensitive details were withheld") from exc
            self._audit.append("read_only_succeeded", tool_id, run_id)
            return result
        finally:
            self._slots.release()

    def approve_and_execute(
        self,
        approval_id: Any,
        enabled_tools: set[str],
        explicit_confirmation: bool,
        context_id: str | None = None,
    ) -> dict[str, Any]:
        if explicit_confirmation is not True:
            raise ApprovalError("Explicit user confirmation is required")
        if not isinstance(approval_id, str) or not approval_id or len(approval_id) > 128:
            raise ApprovalError("A valid approval_id is required")
        if not self._slots.acquire(blocking=False):
            raise ApprovalError("Tool execution capacity reached; retry shortly")
        try:
            with self._lock:
                pending = self._pending.get(approval_id)
                if pending is not None and pending[3] <= self._clock():
                    self._pending.pop(approval_id, None)
                    pending = None
                if pending is not None and pending[4] != context_id:
                    raise ApprovalError("Approval belongs to a different workflow context")
                if pending is not None:
                    self._pending.pop(approval_id, None)
            if pending is None:
                raise ApprovalError("Approval is invalid, expired, or already used")
            tool_id, arguments, _summary, _expires_at, _context_id = pending
            if tool_id not in enabled_tools:
                raise ToolDisabledError(f"Tool '{tool_id}' is disabled by the local user")
            tool = self._registry.get(tool_id)
            self._audit.append("approved_started", tool_id, approval_id)
            try:
                result = self._safe_result(tool, tool.handler(dict(arguments)))
            except Exception as exc:
                self._audit.append("failed", tool_id, approval_id, type(exc).__name__)
                if isinstance(exc, ToolExecutionError):
                    raise ToolExecutionError(
                        "Approved tool execution failed; sensitive details were withheld. "
                        "Inspect the destination before retrying."
                    ) from exc
                raise ToolExecutionError(
                    "Approved tool execution failed; sensitive details were withheld. "
                    "Inspect the destination before retrying."
                ) from exc
            try:
                self._audit.append("succeeded", tool_id, approval_id)
            except OSError as exc:
                raise ToolExecutionError(
                    "Tool completed but audit recording failed; inspect the destination before retrying"
                ) from exc
            return result
        finally:
            self._slots.release()

    def revoke(self, approval_id: str, context_id: str) -> None:
        with self._lock:
            pending = self._pending.get(approval_id)
            if pending is None or pending[4] != context_id:
                return
            self._pending.pop(approval_id, None)
        self._audit.append("revoked", pending[0], approval_id)
