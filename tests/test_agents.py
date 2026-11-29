from __future__ import annotations

import json
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from brain.agents import (
    AgentConfigurationError,
    AgentExecutionError,
    parse_agent_config,
    run_agents,
)
from brain.providers.openai_compatible import call_openai_compatible, validate_base_url


def two_agent_config() -> dict:
    return {
        "agents": [
            {"id": "first", "provider": "openai_compatible", "base_url": "http://localhost:11434/v1", "model": "local-model"},
            {"id": "second", "provider": "openai_compatible", "base_url": "https://models.example/v1", "model": "cloud-model"},
        ]
    }


class AgentConfigurationTests(unittest.TestCase):
    def test_example_configuration_parses(self) -> None:
        config_path = Path(__file__).resolve().parents[1] / "config.example.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))

        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-only", "ANTHROPIC_API_KEY": "test-only"}, clear=True):
            agents, synthesis_agent = parse_agent_config(config)

        self.assertEqual(len(agents), 3)
        self.assertEqual(synthesis_agent, "cloud")

    def test_accepts_loopback_http_and_https_compatible_endpoints(self) -> None:
        agents, _ = parse_agent_config(two_agent_config())

        self.assertEqual([agent.id for agent in agents], ["first", "second"])

    def test_rejects_non_loopback_http_endpoint(self) -> None:
        config = {"agents": [{
            "id": "remote",
            "provider": "openai_compatible",
            "base_url": "http://models.example/v1",
            "model": "model",
        }]}

        with self.assertRaisesRegex(AgentConfigurationError, "HTTPS"):
            parse_agent_config(config)

    def test_rejects_inline_credentials(self) -> None:
        config = {"agents": [{
            "id": "cloud",
            "provider": "openai_compatible",
            "base_url": "https://models.example/v1",
            "model": "model",
            "api_key": "not-accepted",
        }]}

        with self.assertRaisesRegex(AgentConfigurationError, "api_key_env"):
            parse_agent_config(config)

    def test_rejects_missing_synthesis_agent(self) -> None:
        config = two_agent_config()
        config["synthesis_agent"] = "missing"

        with self.assertRaisesRegex(AgentConfigurationError, "synthesis_agent"):
            parse_agent_config(config)

    def test_rejects_missing_environment_credential(self) -> None:
        config = {"agents": [{
            "id": "cloud",
            "provider": "anthropic",
            "model": "sample-model",
            "api_key_env": "JARVIS_TEST_KEY_NOT_SET",
        }]}

        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaisesRegex(AgentConfigurationError, "is not set"):
                parse_agent_config(config)


class OpenAICompatibleClientTests(unittest.TestCase):
    def test_posts_chat_completion_and_extracts_content(self) -> None:
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return b'{"choices":[{"message":{"content":"answer"}}]}'

        with patch("brain.providers.openai_compatible.urllib.request.urlopen", return_value=Response()) as open_url:
            answer = call_openai_compatible(
                "https://models.example/v1",
                "sample-model",
                "system prompt",
                [{"role": "user", "content": "question"}],
                api_key="test-token",
            )

        self.assertEqual(answer, "answer")
        request = open_url.call_args.args[0]
        self.assertEqual(request.full_url, "https://models.example/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer test-token")
        payload = json.loads(request.data)
        self.assertEqual(payload["model"], "sample-model")
        self.assertEqual(payload["messages"][0]["role"], "system")
        self.assertEqual(payload["max_tokens"], 600)

    def test_openai_direct_uses_completion_token_parameter(self) -> None:
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return b'{"choices":[{"message":{"content":"OK"}}]}'

        with patch("brain.providers.openai_compatible.urllib.request.urlopen", return_value=Response()) as open_url:
            call_openai_compatible(
                "https://api.openai.com/v1",
                "gpt-6-luna",
                "system prompt",
                [{"role": "user", "content": "Reply with OK."}],
                api_key="test-token",
                max_tokens=16,
            )

        payload = json.loads(open_url.call_args.args[0].data)
        self.assertEqual(payload["max_completion_tokens"], 16)
        self.assertNotIn("max_tokens", payload)

    def test_accepts_endpoint_without_path(self) -> None:
        self.assertEqual(validate_base_url("https://models.example"), "https://models.example")


class ParallelAgentTests(unittest.TestCase):
    def test_runs_agents_concurrently_and_preserves_configured_order(self) -> None:
        barrier = threading.Barrier(2)

        def fake_call(agent, _system_prompt, _messages):
            barrier.wait(timeout=2)
            return f"response from {agent.id}"

        with patch("brain.agents._call_agent", side_effect=fake_call):
            result = run_agents(two_agent_config(), "system", [{"role": "user", "content": "current question"}], "current question", "notes")

        self.assertEqual([item["id"] for item in result["agent_responses"]], ["first", "second"])
        self.assertEqual(result["answer"], "response from first")
        self.assertIsNone(result["synthesis"])

    def test_optional_synthesis_uses_configured_agent(self) -> None:
        config = two_agent_config()
        config["synthesis_agent"] = "second"

        def fake_call(agent, _system_prompt, messages):
            if "Candidate responses" in messages[0]["content"]:
                return "synthesized response"
            return f"response from {agent.id}"

        with patch("brain.agents._call_agent", side_effect=fake_call) as call:
            result = run_agents(
                config,
                "system",
                [{"role": "user", "content": "question"}],
                "question",
                "notes",
                synthesize=True,
                response_language_instruction="Respond in Spanish (Spain).",
            )

        self.assertEqual(call.call_count, 3)
        self.assertEqual(result["answer"], "synthesized response")
        self.assertEqual(result["synthesis"]["status"], "ok")
        self.assertEqual(result["synthesis"]["agent_id"], "second")
        self.assertTrue(any(
            "Respond in Spanish (Spain)." in call_args.args[1]
            for call_args in call.call_args_list
        ))

    def test_all_failures_are_reported_without_provider_detail(self) -> None:
        with patch("brain.agents._call_agent", side_effect=RuntimeError("secret-token-value")):
            with self.assertRaises(AgentExecutionError) as raised:
                run_agents(two_agent_config(), "system", [], "question", "notes")

        errors = [item["error"] for item in raised.exception.results]
        self.assertTrue(all("secret-token-value" not in error for error in errors))
        self.assertTrue(all(item["status"] == "error" for item in raised.exception.results))


if __name__ == "__main__":
    unittest.main()
