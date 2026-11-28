from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from core.workflows import WorkflowError
from server import call_workflow_planner


class WorkflowPlannerTests(unittest.TestCase):
    def test_uses_one_configured_agent_and_sends_only_task_and_enabled_manifest(self) -> None:
        config = {
            "agents": [
                {"id": "planner", "provider": "openai_compatible", "base_url": "http://127.0.0.1:11434/v1", "model": "local"},
                {"id": "other", "provider": "openai_compatible", "base_url": "https://api.example/v1", "model": "cloud"},
            ],
            "planner_agent": "planner",
        }
        tools = [{"id": "jarvis.vault.search", "enabled": True, "input_schema": {"type": "object"}}]
        with patch("server.call_single_agent", return_value='{"summary":"Search","steps":[]}') as call:
            result = call_workflow_planner(config, "find the release date", tools)

        self.assertEqual(result, '{"summary":"Search","steps":[]}')
        self.assertEqual(call.call_args.kwargs["agent_id"], "planner")
        sent = json.loads(call.call_args.args[2][0]["content"])
        self.assertEqual(sent, {"task": "find the release date", "enabled_tools": tools})
        self.assertNotIn("notes", sent)

    def test_refuses_claude_cli_planning_until_its_tool_permissions_are_constrained(self) -> None:
        with patch("server.call_claude_cli") as cli:
            with self.assertRaisesRegex(WorkflowError, "claude_cli"):
                call_workflow_planner(
                    {"backend": "claude_cli", "model": "claude-opus-4-8"},
                    "plan task",
                    [{"id": "jarvis.vault.search"}],
                )
        cli.assert_not_called()

    def test_legacy_provider_receives_json_plan_contract_without_notes(self) -> None:
        config = {"model": "claude-opus-4-8", "api_key": "test-api-key"}
        tools = [{"id": "jarvis.vault.search"}]
        with patch("server.call_anthropic", return_value='{"summary":"Search","steps":[]}') as call:
            call_workflow_planner(config, "search local notes", tools)

        self.assertIn("strict JSON object", call.call_args.args[2])
        planner_user_message = call.call_args.args[3][0]["content"]
        self.assertIn('"task": "search local notes"', planner_user_message)
        self.assertNotIn("Relevant Notes", planner_user_message)
        self.assertEqual(call.call_args.kwargs["max_tokens"], 1200)


if __name__ == "__main__":
    unittest.main()
