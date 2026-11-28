from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from core.tools import (
    ApprovalError,
    ToolApprovalManager,
    ToolAuditLog,
    ToolDefinition,
    ToolDisabledError,
    ToolError,
    ToolExecutionError,
    ToolRegistry,
    validate_arguments,
)


def build_tool(handler, risk_class="external_write"):
    return ToolDefinition(
        tool_id="sample.perform_action",
        name="Sample action",
        description="Perform an explicitly approved sample action.",
        input_schema={
            "type": "object",
            "properties": {"value": {"type": "string", "maxLength": 32}},
            "required": ["value"],
            "additionalProperties": False,
        },
        risk_class=risk_class,
        capabilities=("sample.action",),
        handler=handler,
        approval_summary=lambda _args: "Perform the sample external action.",
    )


class ToolRegistryTests(unittest.TestCase):
    def test_tools_are_disabled_by_default_and_manifest_omits_handlers(self) -> None:
        registry = ToolRegistry()
        registry.register(build_tool(lambda _args: {"ok": True}))

        manifest = registry.manifest(set())
        self.assertEqual(len(manifest["tools"]), 1)
        self.assertFalse(manifest["tools"][0]["enabled"])
        self.assertEqual(manifest["tools"][0]["risk_class"], "external_write")
        self.assertNotIn("handler", manifest["tools"][0])

        with self.assertRaises(ToolError):
            registry.validate_enabled(["unknown.tool"])

    def test_schema_rejects_missing_unknown_wrong_type_and_oversized_arguments(self) -> None:
        registry = ToolRegistry()
        registry.register(build_tool(lambda _args: {"ok": True}))
        schema = registry.get("sample.perform_action").input_schema

        for arguments in ({}, {"value": "x", "unexpected": True}, {"value": 7}, {"value": "x" * 33}):
            with self.subTest(arguments=arguments):
                with self.assertRaises(ToolError):
                    validate_arguments(schema, arguments)

    def test_duplicate_registration_is_rejected(self) -> None:
        registry = ToolRegistry()
        registry.register(build_tool(lambda _args: {"ok": True}))
        with self.assertRaisesRegex(ToolError, "already registered"):
            registry.register(build_tool(lambda _args: {"ok": True}))


class ToolApprovalTests(unittest.TestCase):
    def make_manager(self, handler, clock=lambda: 10.0):
        registry = ToolRegistry()
        registry.register(build_tool(handler))
        temp = tempfile.TemporaryDirectory()
        audit = ToolAuditLog(Path(temp.name) / "tool-audit.jsonl")
        manager = ToolApprovalManager(registry, audit, ttl_s=5, clock=clock)
        return temp, registry, manager, audit

    def test_sensitive_handler_runs_once_only_after_explicit_approval(self) -> None:
        calls = []
        temp, _registry, manager, audit = self.make_manager(
            lambda args: calls.append(args) or {"receipt": "id-123"}
        )
        self.addCleanup(temp.cleanup)
        enabled = {"sample.perform_action"}

        with self.assertRaises(ToolDisabledError):
            manager.propose("sample.perform_action", {"value": "secret payload"}, set())

        proposal = manager.propose("sample.perform_action", {"value": "secret payload"}, enabled)
        self.assertEqual(proposal["summary"], "Perform the sample external action.")
        self.assertEqual(calls, [])
        with self.assertRaisesRegex(ApprovalError, "Explicit user confirmation"):
            manager.approve_and_execute(proposal["approval_id"], enabled, False)
        self.assertEqual(calls, [])

        result = manager.approve_and_execute(proposal["approval_id"], enabled, True)
        self.assertEqual(result, {"receipt": "id-123"})
        self.assertEqual(calls, [{"value": "secret payload"}])
        with self.assertRaisesRegex(ApprovalError, "invalid, expired, or already used"):
            manager.approve_and_execute(proposal["approval_id"], enabled, True)

        audit_text = audit._path.read_text(encoding="utf-8")
        self.assertNotIn("secret payload", audit_text)
        events = [json.loads(line)["event"] for line in audit_text.splitlines()]
        self.assertEqual(events, ["proposed", "approved_started", "succeeded"])

    def test_expired_approval_is_rejected(self) -> None:
        now = [10.0]
        temp, _registry, manager, _audit = self.make_manager(lambda _args: {"ok": True}, clock=lambda: now[0])
        self.addCleanup(temp.cleanup)
        proposal = manager.propose("sample.perform_action", {"value": "x"}, {"sample.perform_action"})
        now[0] = 16.0

        with self.assertRaisesRegex(ApprovalError, "invalid, expired"):
            manager.approve_and_execute(proposal["approval_id"], {"sample.perform_action"}, True)

    def test_tool_failure_is_recorded_without_leaking_handler_error(self) -> None:
        temp, _registry, manager, audit = self.make_manager(
            lambda _args: (_ for _ in ()).throw(RuntimeError("sensitive provider response"))
        )
        self.addCleanup(temp.cleanup)
        proposal = manager.propose("sample.perform_action", {"value": "x"}, {"sample.perform_action"})

        with self.assertRaisesRegex(ToolExecutionError, "sensitive details were withheld") as raised:
            manager.approve_and_execute(proposal["approval_id"], {"sample.perform_action"}, True)
        self.assertNotIn("sensitive provider response", str(raised.exception))
        audit_text = audit._path.read_text(encoding="utf-8")
        self.assertNotIn("sensitive provider response", audit_text)
        self.assertIn('"event":"failed"', audit_text)

    def test_sensitive_result_fields_are_redacted_before_return(self) -> None:
        temp, _registry, manager, _audit = self.make_manager(
            lambda _args: {"receipt": "draft-id", "refresh_token": "private-token"}
        )
        self.addCleanup(temp.cleanup)
        proposal = manager.propose("sample.perform_action", {"value": "x"}, {"sample.perform_action"})

        result = manager.approve_and_execute(
            proposal["approval_id"], {"sample.perform_action"}, True
        )
        self.assertEqual(result, {"receipt": "draft-id", "refresh_token": "[redacted]"})

    def test_non_read_only_tool_cannot_disable_approval(self) -> None:
        registry = ToolRegistry()
        definition = build_tool(lambda _args: {})
        definition = ToolDefinition(
            tool_id=definition.tool_id,
            name=definition.name,
            description=definition.description,
            input_schema=definition.input_schema,
            risk_class=definition.risk_class,
            capabilities=definition.capabilities,
            handler=definition.handler,
            approval_required=False,
            approval_summary=definition.approval_summary,
        )
        registry.register(definition)
        self.assertTrue(registry.get("sample.perform_action").approval_required)

        with self.assertRaisesRegex(ToolError, "risk_class is not supported"):
            registry.register(ToolDefinition(
                tool_id="bad.tool", name="Bad", description="Bad", input_schema={
                    "type": "object", "properties": {}, "required": [], "additionalProperties": False
                }, risk_class="unrestricted", capabilities=("bad",), handler=lambda _args: {},
            ))


if __name__ == "__main__":
    unittest.main()
