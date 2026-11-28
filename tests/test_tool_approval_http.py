from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import server
from core.tools import ToolApprovalManager, ToolAuditLog, ToolDefinition, ToolRegistry


class ToolApprovalHttpTests(unittest.TestCase):
    def test_registry_manifest_and_explicit_approval_route(self) -> None:
        executed = []
        registry = ToolRegistry()
        registry.register(ToolDefinition(
            tool_id="sample.external_action",
            name="Sample action",
            description="A test-only action.",
            input_schema={
                "type": "object",
                "properties": {"target": {"type": "string", "maxLength": 40}},
                "required": ["target"],
                "additionalProperties": False,
            },
            risk_class="external_write",
            capabilities=("sample.write",),
            handler=lambda args: executed.append(args) or {"receipt_id": "receipt-test"},
            approval_summary=lambda args: f"Write to {args['target']}",
        ))

        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.json"
            config_path.write_text(json.dumps({"enabled_tools": ["sample.external_action"]}), encoding="utf-8")
            approval_manager = ToolApprovalManager(registry, ToolAuditLog(Path(temp_dir) / "audit.jsonl"))
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.JarvisHandler)
            host, port = httpd.server_address
            base_url = f"http://{host}:{port}"
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)

            with (
                patch("server.CONFIG_PATH", config_path),
                patch("server.TOOLS", registry),
                patch("server.TOOL_APPROVALS", approval_manager),
                patch("server.ALLOWED_HOSTS", {f"{host}:{port}"}),
                patch("server.ALLOWED_ORIGINS", {base_url}),
            ):
                thread.start()
                try:
                    with urllib.request.urlopen(base_url + "/tools", timeout=3) as response:
                        manifest = json.loads(response.read())
                    self.assertTrue(manifest["tools"][0]["enabled"])
                    self.assertEqual(manifest["tools"][0]["risk_class"], "external_write")

                    def post(path: str, body: dict, origin: bool = True):
                        headers = {"Content-Type": "application/json"}
                        if origin:
                            headers["Origin"] = base_url
                        request = urllib.request.Request(
                            base_url + path,
                            data=json.dumps(body).encode("utf-8"),
                            headers=headers,
                            method="POST",
                        )
                        return urllib.request.urlopen(request, timeout=3)

                    try:
                        post(
                            "/tools/approvals",
                            {"tool_id": "sample.external_action", "arguments": {"target": "vault"}},
                            origin=False,
                        )
                    except urllib.error.HTTPError as error:
                        try:
                            self.assertEqual(error.code, 403)
                        finally:
                            error.close()
                    else:
                        self.fail("Sensitive tool proposals must require an Origin header")

                    proposal_req = urllib.request.Request(
                        base_url + "/tools/approvals",
                        data=json.dumps({
                            "tool_id": "sample.external_action",
                            "arguments": {"target": "vault"},
                            "summary": "forged summary must be ignored",
                        }).encode("utf-8"),
                        headers={"Content-Type": "application/json", "Origin": base_url},
                        method="POST",
                    )
                    with urllib.request.urlopen(proposal_req, timeout=3) as response:
                        proposal = json.loads(response.read())
                    self.assertEqual(proposal["summary"], "Write to vault")
                    self.assertEqual(executed, [])

                    confirm_req = urllib.request.Request(
                        base_url + "/tools/approvals/confirm",
                        data=json.dumps({"approval_id": proposal["approval_id"], "confirm": True}).encode("utf-8"),
                        headers={"Content-Type": "application/json", "Origin": base_url},
                        method="POST",
                    )
                    with urllib.request.urlopen(confirm_req, timeout=3) as response:
                        confirmed = json.loads(response.read())
                    self.assertEqual(confirmed["result"], {"receipt_id": "receipt-test"})
                    self.assertEqual(executed, [{"target": "vault"}])
                finally:
                    httpd.shutdown()
                    thread.join(timeout=3)
                    httpd.server_close()


if __name__ == "__main__":
    unittest.main()
