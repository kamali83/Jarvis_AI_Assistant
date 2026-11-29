from __future__ import annotations

import json
import re
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

import server
from core.ui_translation import (
    MAX_UI_TRANSLATION_KEYS,
    SUPPORTED_UI_LOCALES,
    UI_BOOTSTRAP_TRANSLATIONS,
    UI_TRANSLATION_MESSAGES,
    UITranslationError,
    parse_ui_translation_response,
    validate_ui_translation_request,
)


class UITranslationKeyParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.keys: set[str] = set()

    def handle_starttag(self, _tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if name.startswith("data-i18n") and isinstance(value, str):
                self.keys.add(value)


class UITranslationValidationTests(unittest.TestCase):
    def test_bootstrap_copy_exists_for_every_supported_locale(self) -> None:
        self.assertEqual(set(UI_BOOTSTRAP_TRANSLATIONS), set(SUPPORTED_UI_LOCALES))
        for translations in UI_BOOTSTRAP_TRANSLATIONS.values():
            self.assertTrue(set(translations).issubset(UI_TRANSLATION_MESSAGES))

    def test_html_translation_attributes_reference_catalog_keys(self) -> None:
        parser = UITranslationKeyParser()
        parser.feed((Path(__file__).resolve().parents[1] / "viewer" / "index.html").read_text(encoding="utf-8"))
        self.assertTrue(parser.keys)
        self.assertEqual(parser.keys - UI_TRANSLATION_MESSAGES.keys(), set())

    def test_browser_translation_keys_exist_in_catalog(self) -> None:
        root = Path(__file__).resolve().parents[1]
        patterns = (
            re.compile(r'\b(?:t|setUiText|setStatusKey)\(\s*["\']([^"\']+)["\']'),
            re.compile(r'\.setText\([^,]+,\s*["\']([^"\']+)["\']'),
        )
        used: set[str] = set()
        for path in (root / "viewer" / "js").glob("*.js"):
            text = path.read_text(encoding="utf-8")
            for pattern in patterns:
                used.update(pattern.findall(text))
        self.assertEqual(used - UI_TRANSLATION_MESSAGES.keys(), set())

    def test_request_accepts_only_known_locale_message_keys_and_agent_id(self) -> None:
        self.assertEqual(
            validate_ui_translation_request("es-ES", ["ui.translate"], "local-agent"),
            ("es-ES", ["ui.translate"], "local-agent"),
        )
        for locale, keys, agent_id in (
            ("es-MX", ["ui.translate"], "local-agent"),
            ("es-ES", ["user.supplied.text"], "local-agent"),
            ("es-ES", ["ui.translate", "ui.translate"], "local-agent"),
            ("es-ES", ["ui.translate"], "bad agent"),
        ):
            with self.subTest(locale=locale, keys=keys, agent_id=agent_id), self.assertRaises(UITranslationError):
                validate_ui_translation_request(locale, keys, agent_id)

    def test_response_must_match_requested_keys_and_preserve_placeholders(self) -> None:
        valid = json.dumps({"translations": {"focus.running": "Enfoque {{time}}{{topic}}"}})
        self.assertEqual(
            parse_ui_translation_response(valid, ["focus.running"]),
            {"focus.running": "Enfoque {{time}}{{topic}}"},
        )
        invalid_outputs = (
            '{"translations":{"focus.running":"Enfoque {{time}}"}}',
            '{"translations":{"focus.running":"<b>Enfoque {{time}}{{topic}}</b>"}}',
            '{"translations":{"focus.running":"Enfoque {{time}}{{topic}}","extra":"x"}}',
        )
        for raw in invalid_outputs:
            with self.subTest(raw=raw), self.assertRaises(UITranslationError):
                parse_ui_translation_response(raw, ["focus.running"])


class UITranslationHTTPTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.config_path = Path(self.temp_dir.name) / "config.json"
        self.config_path.write_text(json.dumps({
            "agents": [{
                "id": "local-agent",
                "provider": "openai_compatible",
                "model": "local-test-model",
                "base_url": "http://127.0.0.1:11434/v1",
            }],
        }), encoding="utf-8")
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.JarvisHandler)
        self.addCleanup(self.httpd.server_close)
        host, port = self.httpd.server_address
        self.base_url = f"http://{host}:{port}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.httpd.shutdown)
        self.addCleanup(self.thread.join, 3)
        self.host_patch = patch("server.ALLOWED_HOSTS", {f"{host}:{port}"})
        self.origin_patch = patch("server.ALLOWED_ORIGINS", {self.base_url})
        self.config_patch = patch("server.CONFIG_PATH", self.config_path)
        self.host_patch.start()
        self.origin_patch.start()
        self.config_patch.start()
        self.addCleanup(self.host_patch.stop)
        self.addCleanup(self.origin_patch.stop)
        self.addCleanup(self.config_patch.stop)

    def request(self, path: str, payload: dict | None = None, include_origin: bool = True) -> tuple[int, dict]:
        headers = {"Content-Type": "application/json"}
        if include_origin:
            headers["Origin"] = self.base_url
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(self.base_url + path, data=data, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, json.loads(exc.read())
            finally:
                exc.close()

    def test_catalog_exposes_locales_and_fixed_messages_without_provider_calls(self) -> None:
        with patch("server.call_single_agent") as call_agent:
            status, body = self.request("/i18n/catalog")
        self.assertEqual(status, 200)
        self.assertEqual(body["locales"], list(SUPPORTED_UI_LOCALES))
        self.assertEqual(body["max_keys_per_request"], MAX_UI_TRANSLATION_KEYS)
        self.assertEqual(body["messages"], UI_TRANSLATION_MESSAGES)
        self.assertEqual(set(body["bootstrap"]), set(SUPPORTED_UI_LOCALES))
        call_agent.assert_not_called()

    def test_translation_sends_only_catalog_messages_to_selected_agent(self) -> None:
        keys = ["ui.translate", "focus.running"]
        model_response = json.dumps({
            "translations": {
                "ui.translate": "Traducir interfaz",
                "focus.running": "Enfoque {{time}}{{topic}}",
            },
        })
        with patch("server.call_single_agent", return_value=model_response) as call_agent:
            status, body = self.request("/xlate", {
                "locale": "es-ES",
                "agent_id": "local-agent",
                "keys": keys,
            })

        self.assertEqual(status, 200)
        self.assertEqual(body["translations"], json.loads(model_response)["translations"])
        self.assertEqual(call_agent.call_args.kwargs["agent_id"], "local-agent")
        user_payload = json.loads(call_agent.call_args.args[2][0]["content"])
        self.assertEqual(user_payload, {
            "locale": "es-ES",
            "messages": {key: UI_TRANSLATION_MESSAGES[key] for key in keys},
        })
        self.assertNotIn("notes", user_payload)
        self.assertNotIn("questions", user_payload)

    def test_rejects_unknown_fields_keys_and_missing_origin_before_model_call(self) -> None:
        with patch("server.call_single_agent") as call_agent:
            unknown_field_status, _ = self.request("/xlate", {
                "locale": "es-ES", "agent_id": "local-agent", "keys": ["ui.translate"],
                "source_text": "private note text",
            })
            unknown_key_status, _ = self.request("/xlate", {
                "locale": "es-ES", "agent_id": "local-agent", "keys": ["private.note"],
            })
            origin_status, _ = self.request("/xlate", {
                "locale": "es-ES", "agent_id": "local-agent", "keys": ["ui.translate"],
            }, include_origin=False)
        self.assertEqual(unknown_field_status, 400)
        self.assertEqual(unknown_key_status, 400)
        self.assertEqual(origin_status, 403)
        call_agent.assert_not_called()

    def test_rejects_untrusted_model_output(self) -> None:
        raw = json.dumps({"translations": {"ui.translate": "<script>alert(1)</script>"}})
        with patch("server.call_single_agent", return_value=raw):
            status, body = self.request("/xlate", {
                "locale": "es-ES", "agent_id": "local-agent", "keys": ["ui.translate"],
            })
        self.assertEqual(status, 502)
        self.assertIn("unsafe UI string", body["error"])

    def test_refuses_unconstrained_cli_backend_without_invoking_it(self) -> None:
        self.config_path.write_text(json.dumps({"backend": "claude_cli"}), encoding="utf-8")
        with patch("server.call_active_brain") as call_legacy:
            status, body = self.request("/xlate", {
                "locale": "es-ES",
                "agent_id": "legacy",
                "keys": ["ui.translate"],
            })
        self.assertEqual(status, 403)
        self.assertIn("disabled for claude_cli", body["error"])
        call_legacy.assert_not_called()


if __name__ == "__main__":
    unittest.main()
