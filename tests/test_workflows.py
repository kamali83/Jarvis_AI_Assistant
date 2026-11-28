from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from core.tools import ApprovalError, ToolApprovalManager, ToolAuditLog, ToolDefinition, ToolRegistry
from core.workflows import WorkflowError, WorkflowManager, validate_plan


def make_registry(read_calls: list, write_calls: list) -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(ToolDefinition(
        tool_id="jarvis.lookup",
        name="Local lookup",
        description="Look up a local value.",
        input_schema={
            "type": "object",
            "properties": {"query": {"type": "string", "maxLength": 120}},
            "required": ["query"],
            "additionalProperties": False,
        },
        risk_class="read_only",
        capabilities=("local.lookup",),
        handler=lambda args: read_calls.append(args) or {"matches": [{"excerpt": "Approved result"}]},
        approval_required=False,
        workflow_allowed=True,
        output_schema={
            "type": "object",
            "properties": {
                "matches": {
                    "type": "array",
                    "maxItems": 2,
                    "items": {
                        "type": "object",
                        "properties": {"excerpt": {"type": "string", "maxLength": 200}},
                        "required": ["excerpt"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["matches"],
            "additionalProperties": False,
        },
    ))
    registry.register(ToolDefinition(
        tool_id="sample.external_write",
        name="External write",
        description="Write an approved value.",
        input_schema={
            "type": "object",
            "properties": {"value": {"type": "string", "maxLength": 300}},
            "required": ["value"],
            "additionalProperties": False,
        },
        risk_class="external_write",
        capabilities=("sample.write",),
        handler=lambda args: write_calls.append(args) or {"receipt": "write-1"},
        approval_required=True,
        approval_summary=lambda args: f"Write this value: {args['value']}",
        workflow_allowed=True,
        output_schema={
            "type": "object",
            "properties": {"receipt": {"type": "string", "maxLength": 100}},
            "required": ["receipt"],
            "additionalProperties": False,
        },
    ))
    return registry


class WorkflowValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.read_calls = []
        self.write_calls = []
        self.registry = make_registry(self.read_calls, self.write_calls)

    def test_plan_allows_only_enabled_tools_and_prior_step_references(self) -> None:
        raw = {
            "summary": "Find a value, then use it in a write.",
            "steps": [
                {"id": "lookup", "tool_id": "jarvis.lookup", "arguments": {"query": "release notes"}},
                {
                    "id": "write",
                    "tool_id": "sample.external_write",
                    "arguments": {"value": {"$ref": {"step_id": "lookup", "path": ["matches", 0, "excerpt"]}}},
                },
            ],
        }
        parsed = validate_plan(raw, self.registry, {"jarvis.lookup", "sample.external_write"})
        self.assertEqual(parsed["steps"][1]["arguments"]["value"]["$ref"]["step_id"], "lookup")

    def test_plan_rejects_unknown_tool_and_forward_reference(self) -> None:
        unknown = {"summary": "unknown", "steps": [{"id": "x", "tool_id": "system.exec", "arguments": {}}]}
        with self.assertRaisesRegex(Exception, "unregistered or disabled"):
            validate_plan(unknown, self.registry, set())

        forward = {
            "summary": "forward reference",
            "steps": [{
                "id": "first",
                "tool_id": "sample.external_write",
                "arguments": {"value": {"$ref": {"step_id": "later", "path": ["value"]}}},
            }],
        }
        with self.assertRaisesRegex(WorkflowError, "earlier step"):
            validate_plan(forward, self.registry, {"sample.external_write"})

    def test_rejects_markdown_or_malformed_model_output(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            approvals = ToolApprovalManager(self.registry, ToolAuditLog(Path(temp_dir) / "audit.jsonl"))
            workflows = WorkflowManager(self.registry, approvals, planner=lambda _task, _tools: "```json {} ```")
            with self.assertRaisesRegex(WorkflowError, "invalid JSON"):
                workflows.plan("search and write", {"jarvis.lookup"})


class WorkflowExecutionTests(unittest.TestCase):
    def test_read_only_steps_wait_for_start_and_writes_wait_for_separate_approval(self) -> None:
        read_calls = []
        write_calls = []
        registry = make_registry(read_calls, write_calls)
        plan = {
            "summary": "Find a release-note excerpt and prepare an external write.",
            "steps": [
                {"id": "lookup", "tool_id": "jarvis.lookup", "arguments": {"query": "release notes"}},
                {
                    "id": "write",
                    "tool_id": "sample.external_write",
                    "arguments": {"value": {"$ref": {"step_id": "lookup", "path": ["matches", 0, "excerpt"]}}},
                },
            ],
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            approvals = ToolApprovalManager(registry, ToolAuditLog(Path(temp_dir) / "audit.jsonl"))
            workflows = WorkflowManager(registry, approvals, planner=lambda _task, _tools: json.dumps(plan))
            enabled = {"jarvis.lookup", "sample.external_write"}
            draft = workflows.plan("find and use a release note", enabled)

            self.assertEqual(draft["state"], "planned")
            self.assertEqual(read_calls, [])
            self.assertEqual(write_calls, [])
            with self.assertRaisesRegex(WorkflowError, "Explicit confirmation"):
                workflows.start(draft["workflow_id"], enabled, False)
            self.assertEqual(read_calls, [])

            running = workflows.start(draft["workflow_id"], enabled, True)
            self.assertEqual(running["state"], "awaiting_approval")
            self.assertEqual(read_calls, [{"query": "release notes"}])
            self.assertEqual(write_calls, [])
            self.assertEqual(running["steps"][1]["approval_arguments"], {"value": "Approved result"})

            approval_id = running["pending_approval"]["approval_id"]
            with self.assertRaisesRegex(ApprovalError, "different workflow context"):
                approvals.approve_and_execute(approval_id, enabled, True)
            self.assertEqual(write_calls, [])
            with self.assertRaisesRegex(WorkflowError, "Explicit confirmation"):
                workflows.approve_step(draft["workflow_id"], approval_id, enabled, False)
            self.assertEqual(write_calls, [])

            completed = workflows.approve_step(draft["workflow_id"], approval_id, enabled, True)
            self.assertEqual(completed["state"], "completed")
            self.assertEqual(write_calls, [{"value": "Approved result"}])
            self.assertEqual(completed["steps"][1]["result"], {"receipt": "write-1"})

    def test_cancelling_workflow_revokes_its_pending_write_approval(self) -> None:
        read_calls = []
        write_calls = []
        registry = make_registry(read_calls, write_calls)
        plan = {
            "summary": "One external write",
            "steps": [{
                "id": "write",
                "tool_id": "sample.external_write",
                "arguments": {"value": "reviewed value"},
            }],
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            approvals = ToolApprovalManager(registry, ToolAuditLog(Path(temp_dir) / "audit.jsonl"))
            workflows = WorkflowManager(registry, approvals, planner=lambda _task, _tools: json.dumps(plan))
            enabled = {"sample.external_write"}
            draft = workflows.plan("write something", enabled)
            awaiting = workflows.start(draft["workflow_id"], enabled, True)
            approval_id = awaiting["pending_approval"]["approval_id"]

            cancelled = workflows.cancel(draft["workflow_id"])
            self.assertEqual(cancelled["state"], "cancelled")
            with self.assertRaisesRegex(ApprovalError, "invalid, expired, or already used"):
                approvals.approve_and_execute(
                    approval_id,
                    enabled,
                    True,
                    context_id=draft["workflow_id"],
                )
            self.assertEqual(write_calls, [])


if __name__ == "__main__":
    unittest.main()
