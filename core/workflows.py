"""Bounded sequential workflows for model-proposed, allowlisted tool steps."""

from __future__ import annotations

import json
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from core.tools import (
    ApprovalError,
    ToolApprovalManager,
    ToolDefinition,
    ToolDisabledError,
    ToolError,
    ToolExecutionError,
    ToolRegistry,
    validate_arguments,
)

MAX_WORKFLOW_TASK_CHARS = 2000
MAX_PLAN_BYTES = 32 * 1024
MAX_WORKFLOW_STEPS = 6
MAX_WORKFLOWS = 16
WORKFLOW_TTL_S = 900.0
MAX_WORKFLOW_RUN_S = 60.0
MAX_WORKFLOW_TOTAL_RESULT_BYTES = 128 * 1024
MAX_CONCURRENT_PLANNERS = 2
STEP_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")


class WorkflowError(ValueError):
    """A workflow plan or state transition is invalid."""


class WorkflowCapacityError(WorkflowError):
    """The bounded workflow store is full."""


def _is_reference(value: Any) -> bool:
    return isinstance(value, dict) and set(value) == {"$ref"}


def _contains_reference(value: Any) -> bool:
    if isinstance(value, dict):
        return "$ref" in value or any(_contains_reference(child) for child in value.values())
    if isinstance(value, list):
        return any(_contains_reference(child) for child in value)
    return False


def _reference_schema(value: Any, earlier_steps: dict[str, ToolDefinition]) -> dict[str, Any]:
    if not _is_reference(value):
        raise WorkflowError("A result reference must occupy the complete argument value")
    reference = value["$ref"]
    if not isinstance(reference, dict) or set(reference) != {"step_id", "path"}:
        raise WorkflowError("A workflow reference must contain only step_id and path")
    step_id = reference["step_id"]
    path = reference["path"]
    if not isinstance(step_id, str) or step_id not in earlier_steps:
        raise WorkflowError("Workflow references must point to an earlier step")
    if not isinstance(path, list) or not path or len(path) > 8:
        raise WorkflowError("Workflow reference path is invalid")
    schema = earlier_steps[step_id].output_schema
    if schema is None:
        raise WorkflowError("A workflow step cannot reference a tool without an output schema")
    for part in path:
        if isinstance(part, str) and not part.startswith("__") and schema.get("type") == "object":
            properties = schema.get("properties", {})
            if part not in properties:
                raise WorkflowError("Workflow reference names an unknown output field")
            schema = properties[part]
        elif isinstance(part, int) and not isinstance(part, bool) and schema.get("type") == "array":
            if not 0 <= part < schema.get("maxItems", 0):
                raise WorkflowError("Workflow reference array index is outside the declared output bound")
            schema = schema["items"]
        else:
            raise WorkflowError("Workflow reference path is incompatible with the output schema")
    return schema


def _validate_planned_arguments(
    definition: ToolDefinition,
    arguments: Any,
    earlier_steps: dict[str, ToolDefinition],
) -> dict[str, Any]:
    if not isinstance(arguments, dict):
        raise WorkflowError("Each workflow step arguments field must be an object")
    try:
        encoded = json.dumps(arguments, ensure_ascii=False, allow_nan=False).encode("utf-8")
        if len(encoded) > 16 * 1024:
            raise WorkflowError("Workflow step arguments exceed the size limit")
        schema = definition.input_schema
        properties = schema["properties"]
        required = schema.get("required", [])
        missing = [key for key in required if key not in arguments]
        unknown = set(arguments) - set(properties)
        if missing or unknown:
            raise WorkflowError("Workflow step arguments do not match the registered schema")
        for key, value in arguments.items():
            rule = properties[key]
            if _is_reference(value):
                ref_schema = _reference_schema(value, earlier_steps)
                if ref_schema.get("type") != rule.get("type"):
                    raise WorkflowError("Workflow reference type does not match the destination argument")
                continue
            if _contains_reference(value):
                raise WorkflowError("Workflow references must occupy a complete top-level argument")
            validate_arguments(
                {
                    "type": "object",
                    "properties": {key: rule},
                    "required": [key],
                    "additionalProperties": False,
                },
                {key: value},
            )
        return json.loads(encoded.decode("utf-8"))
    except (TypeError, json.JSONDecodeError) as exc:
        raise WorkflowError("Workflow step arguments must be valid JSON") from exc


def validate_plan(raw_plan: Any, registry: ToolRegistry, enabled_tools: set[str]) -> dict[str, Any]:
    if not isinstance(raw_plan, dict) or set(raw_plan) != {"summary", "steps"}:
        raise WorkflowError("The planner must return exactly summary and steps")
    summary = raw_plan.get("summary")
    steps = raw_plan.get("steps")
    if (
        not isinstance(summary, str)
        or not summary.strip()
        or len(summary) > 500
        or any(ord(char) < 32 and char not in "\t" for char in summary)
    ):
        raise WorkflowError("Workflow summary must be plain text up to 500 characters")
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_WORKFLOW_STEPS:
        raise WorkflowError(f"Workflow must contain 1 to {MAX_WORKFLOW_STEPS} steps")

    normalized: list[dict[str, Any]] = []
    prior_steps: dict[str, ToolDefinition] = {}
    for raw_step in steps:
        if not isinstance(raw_step, dict) or set(raw_step) != {"id", "tool_id", "arguments"}:
            raise WorkflowError("Each step must contain exactly id, tool_id, and arguments")
        step_id = raw_step.get("id")
        tool_id = raw_step.get("tool_id")
        if not isinstance(step_id, str) or not STEP_ID_RE.fullmatch(step_id) or step_id in prior_steps:
            raise WorkflowError("Workflow step IDs must be unique lower-case identifiers")
        if not isinstance(tool_id, str) or tool_id not in enabled_tools:
            raise ToolDisabledError("Workflow references an unregistered or disabled tool")
        definition = registry.get(tool_id)
        if not definition.workflow_allowed:
            raise WorkflowError(f"Tool '{tool_id}' is not approved for workflow plans")
        arguments = _validate_planned_arguments(definition, raw_step.get("arguments"), prior_steps)
        normalized.append({"id": step_id, "tool_id": tool_id, "arguments": arguments})
        prior_steps[step_id] = definition
    encoded = json.dumps({"summary": summary.strip(), "steps": normalized}, ensure_ascii=False).encode("utf-8")
    if len(encoded) > MAX_PLAN_BYTES:
        raise WorkflowError("Workflow plan exceeds the size limit")
    return {"summary": summary.strip(), "steps": normalized}


def _resolve_references(value: Any, outputs: dict[str, dict[str, Any]], depth: int = 0) -> Any:
    if depth > 8:
        raise WorkflowError("Workflow result references exceed the allowed nesting depth")
    if _is_reference(value):
        reference = value["$ref"]
        resolved: Any = outputs.get(reference["step_id"])
        if resolved is None:
            raise WorkflowError("A referenced workflow step has no result")
        for part in reference["path"]:
            if isinstance(part, str) and isinstance(resolved, dict) and part in resolved:
                resolved = resolved[part]
            elif isinstance(part, int) and isinstance(resolved, list) and part < len(resolved):
                resolved = resolved[part]
            else:
                raise WorkflowError("A workflow reference path does not exist in its source result")
        return resolved
    if isinstance(value, dict):
        return {key: _resolve_references(child, outputs, depth + 1) for key, child in value.items()}
    if isinstance(value, list):
        return [_resolve_references(child, outputs, depth + 1) for child in value]
    return value


@dataclass
class WorkflowRecord:
    workflow_id: str
    task: str
    summary: str
    steps: list[dict[str, Any]]
    expires_at: float
    started_at: float | None = None
    state: str = "planned"
    next_step: int = 0
    results: dict[str, dict[str, Any]] = field(default_factory=dict)
    pending_approval: dict[str, Any] | None = None
    pending_arguments: dict[str, Any] | None = None
    pending_step_id: str | None = None
    error: str | None = None
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)


class WorkflowManager:
    """Keep bounded, in-memory plans and resume them only through explicit actions."""

    def __init__(
        self,
        registry: ToolRegistry,
        approvals: ToolApprovalManager,
        planner: Callable[[str, list[dict[str, Any]]], str] | None = None,
        clock: Callable[[], float] = time.monotonic,
        ttl_s: float = WORKFLOW_TTL_S,
    ) -> None:
        if ttl_s <= 0:
            raise ValueError("workflow TTL must be positive")
        self._registry = registry
        self._approvals = approvals
        self._planner = planner
        self._clock = clock
        self._ttl_s = ttl_s
        self._lock = threading.Lock()
        self._planner_slots = threading.BoundedSemaphore(MAX_CONCURRENT_PLANNERS)
        self._workflows: dict[str, WorkflowRecord] = {}

    def plan(
        self,
        task: Any,
        enabled_tools: set[str],
        planner: Callable[[str, list[dict[str, Any]]], str] | None = None,
    ) -> dict[str, Any]:
        if not isinstance(task, str) or not task.strip() or len(task) > MAX_WORKFLOW_TASK_CHARS:
            raise WorkflowError(f"task must contain 1..{MAX_WORKFLOW_TASK_CHARS} characters")
        if any(ord(char) < 32 and char not in "\n\t\r" for char in task):
            raise WorkflowError("task contains invalid control characters")
        planner_fn = planner or self._planner
        if planner_fn is None:
            raise WorkflowError("No workflow planner is configured")
        definitions = [
            tool for tool in self._registry.manifest(enabled_tools)["tools"]
            if tool["enabled"] and tool["workflow_allowed"]
        ]
        if not definitions:
            raise ToolDisabledError("Enable at least one tool in config.json before planning workflows")
        if not self._planner_slots.acquire(blocking=False):
            raise WorkflowCapacityError("Workflow planner is busy; retry shortly")
        try:
            raw = planner_fn(task.strip(), definitions)
        finally:
            self._planner_slots.release()
        try:
            parsed = json.loads(raw)
        except (TypeError, json.JSONDecodeError) as exc:
            raise WorkflowError("Planner returned invalid JSON; no tools were run") from exc
        validated = validate_plan(parsed, self._registry, enabled_tools)
        now = self._clock()
        with self._lock:
            self._workflows = {
                key: record for key, record in self._workflows.items() if record.expires_at > now
            }
            if len(self._workflows) >= MAX_WORKFLOWS:
                for key, record in list(self._workflows.items()):
                    if record.state in {"completed", "cancelled", "failed"}:
                        del self._workflows[key]
                        if len(self._workflows) < MAX_WORKFLOWS:
                            break
            if len(self._workflows) >= MAX_WORKFLOWS:
                raise WorkflowCapacityError("Workflow plan capacity reached; finish or wait for a plan to expire")
            workflow_id = secrets.token_urlsafe(24)
            record = WorkflowRecord(
                workflow_id=workflow_id,
                task=task.strip(),
                summary=validated["summary"],
                steps=validated["steps"],
                expires_at=now + self._ttl_s,
            )
            self._workflows[workflow_id] = record
        return self.public_state(record)

    def get(self, workflow_id: Any) -> WorkflowRecord:
        if not isinstance(workflow_id, str) or not workflow_id or len(workflow_id) > 128:
            raise WorkflowError("workflow_id is invalid")
        with self._lock:
            record = self._workflows.get(workflow_id)
        if record is None or record.expires_at <= self._clock():
            raise WorkflowError("Workflow is missing or expired")
        return record

    def start(self, workflow_id: Any, enabled_tools: set[str], explicit_confirmation: bool) -> dict[str, Any]:
        if explicit_confirmation is not True:
            raise WorkflowError("Explicit confirmation is required to start a workflow")
        record = self.get(workflow_id)
        with record.lock:
            if record.state != "planned":
                raise WorkflowError("Workflow has already started or finished")
            record.state = "running"
            record.started_at = self._clock()
            return self._advance(record, enabled_tools)

    def snapshot(self, workflow_id: Any) -> dict[str, Any]:
        record = self.get(workflow_id)
        with record.lock:
            return self.public_state(record)

    def cancel(self, workflow_id: Any) -> dict[str, Any]:
        record = self.get(workflow_id)
        with record.lock:
            if record.state not in {"planned", "awaiting_approval"}:
                raise WorkflowError("Only a planned or approval-waiting workflow can be cancelled")
            if record.pending_approval:
                self._approvals.revoke(record.pending_approval["approval_id"], record.workflow_id)
            record.state = "cancelled"
            record.pending_approval = None
            record.pending_arguments = None
            record.pending_step_id = None
            return self.public_state(record)

    def approve_step(
        self,
        workflow_id: Any,
        approval_id: Any,
        enabled_tools: set[str],
        explicit_confirmation: bool,
    ) -> dict[str, Any]:
        if explicit_confirmation is not True:
            raise WorkflowError("Explicit confirmation is required for this tool step")
        record = self.get(workflow_id)
        with record.lock:
            pending = record.pending_approval
            if record.state != "awaiting_approval" or not pending:
                raise WorkflowError("Workflow is not waiting for a tool approval")
            if approval_id != pending["approval_id"]:
                raise WorkflowError("Approval ID does not match this workflow step")
            try:
                result = self._approvals.approve_and_execute(
                    approval_id,
                    enabled_tools,
                    explicit_confirmation=True,
                    context_id=record.workflow_id,
                )
            except (ApprovalError, ToolDisabledError, ToolExecutionError, ToolError) as exc:
                record.state = "failed"
                record.error = str(exc)
                record.pending_approval = None
                record.pending_arguments = None
                record.pending_step_id = None
                raise WorkflowError(str(exc)) from exc
            step_id = record.steps[record.next_step]["id"]
            self._store_result(record, step_id, result)
            record.next_step += 1
            record.pending_approval = None
            record.pending_arguments = None
            record.pending_step_id = None
            record.state = "running"
            return self._advance(record, enabled_tools)

    def _advance(self, record: WorkflowRecord, enabled_tools: set[str]) -> dict[str, Any]:
        try:
            while record.next_step < len(record.steps):
                if record.started_at is not None and self._clock() - record.started_at > MAX_WORKFLOW_RUN_S:
                    raise WorkflowError("Workflow exceeded its run-time limit")
                step = record.steps[record.next_step]
                if step["tool_id"] not in enabled_tools:
                    raise ToolDisabledError("A workflow tool was disabled before execution")
                tool = self._registry.get(step["tool_id"])
                arguments = _resolve_references(step["arguments"], record.results)
                arguments = validate_arguments(tool.input_schema, arguments)
                if tool.risk_class == "read_only" and not tool.approval_required:
                    result = self._approvals.execute_read_only(tool.tool_id, arguments, enabled_tools)
                    self._store_result(record, step["id"], result)
                    record.next_step += 1
                    continue

                proposal = self._approvals.propose(
                    tool.tool_id,
                    arguments,
                    enabled_tools,
                    context_id=record.workflow_id,
                )
                record.pending_approval = proposal
                record.pending_arguments = arguments
                record.pending_step_id = step["id"]
                record.state = "awaiting_approval"
                return self.public_state(record)

            record.state = "completed"
            return self.public_state(record)
        except Exception as exc:
            record.state = "failed"
            record.error = str(exc) if isinstance(exc, (ToolError, WorkflowError)) else "Workflow step failed; details withheld"
            record.pending_approval = None
            record.pending_arguments = None
            record.pending_step_id = None
            raise WorkflowError(record.error) from exc

    @staticmethod
    def _store_result(record: WorkflowRecord, step_id: str, result: dict[str, Any]) -> None:
        combined = {**record.results, step_id: result}
        try:
            size = len(json.dumps(combined, ensure_ascii=False, allow_nan=False).encode("utf-8"))
        except (TypeError, ValueError) as exc:
            raise WorkflowError("Workflow result is not valid JSON") from exc
        if size > MAX_WORKFLOW_TOTAL_RESULT_BYTES:
            raise WorkflowError("Workflow results exceed the aggregate size limit")
        record.results[step_id] = result

    def public_state(self, record: WorkflowRecord) -> dict[str, Any]:
        return {
            "workflow_id": record.workflow_id,
            "task": record.task,
            "summary": record.summary,
            "state": record.state,
            "steps": [
                {
                    **step,
                    "state": (
                        "completed" if step["id"] in record.results
                        else "awaiting_approval" if record.pending_step_id == step["id"]
                        else "pending"
                    ),
                    "approval_arguments": (
                        record.pending_arguments
                        if record.pending_step_id == step["id"]
                        else None
                    ),
                    "result": record.results.get(step["id"]),
                }
                for step in record.steps
            ],
            "next_step": record.next_step,
            "pending_approval": record.pending_approval,
            "error": record.error,
            "expires_in_seconds": max(0, int(record.expires_at - self._clock())),
        }
