from __future__ import annotations

import subprocess
import unittest
from unittest.mock import patch

from brain.providers.anthropic import call_claude_cli


class ClaudeCliTests(unittest.TestCase):
    def test_cli_disables_tools_customizations_and_session_persistence(self) -> None:
        completed = subprocess.CompletedProcess(args=[], returncode=0, stdout="answer", stderr="")
        with patch("brain.providers.anthropic.subprocess.run", return_value=completed) as run:
            answer = call_claude_cli("trusted system", "untrusted question")

        command = run.call_args.args[0]
        self.assertEqual(answer, "answer")
        self.assertIn("--safe-mode", command)
        self.assertIn("--restricted", command)
        self.assertIn("--disable-slash-commands", command)
        self.assertIn("--no-session-persistence", command)
        self.assertIn("--strict-mcp-config", command)
        self.assertEqual(command[command.index("--tools") + 1], "")
        self.assertEqual(command[command.index("--disallowedTools") + 1], "mcp__*")
        self.assertEqual(run.call_args.kwargs["stdin"], subprocess.DEVNULL)
        self.assertNotIn("shell", run.call_args.kwargs)


if __name__ == "__main__":
    unittest.main()
