#!/usr/bin/env python3
"""JARVIS live end-to-end preflight harness. Exit 0 only when all checks pass."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
PREFLIGHT_PORT = 4799
BASE_URL = f"http://127.0.0.1:{PREFLIGHT_PORT}"


class Preflight:
    def __init__(self) -> None:
        self.passed = 0
        self.failed = 0
        self.warned = 0

    def ok(self, name: str, detail: str = "") -> None:
        self.passed += 1
        print(f"[PASS] {name}" + (f" — {detail}" if detail else ""))

    def fail(self, name: str, detail: str = "") -> None:
        self.failed += 1
        print(f"[FAIL] {name}" + (f" — {detail}" if detail else ""))

    def warn(self, name: str, detail: str = "") -> None:
        self.warned += 1
        print(f"[WARN] {name}" + (f" — {detail}" if detail else ""))


def _valid_voice_language_profile(value: Any) -> bool:
    if not isinstance(value, list) or len(value) > 128:
        return False
    if not all(
        isinstance(language, str)
        and language == language.lower()
        and language.isalpha()
        and 2 <= len(language) <= 3
        for language in value
    ):
        return False
    return len(set(value)) == len(value)


def post_json(path: str, payload: dict, origin: str = BASE_URL) -> tuple[int, dict]:
    req = urllib.request.Request(
        BASE_URL + path,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Origin": origin},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            data = json.loads(body)
        except json.JSONDecodeError:
            data = {"error": body[:300]}
        # For tests that intentionally expect 400/403 errors, re-raise
        if exc.code in (400, 403, 404):
            raise
        # For 502 (upstream LLM) return the data so callers can inspect nodes/prepass
        return exc.code, data


def run_live_preflight() -> int:
    pf = Preflight()

    # 1. Security: config.json perms & .gitignore
    cfg_path = ROOT / "config.json"
    if cfg_path.is_file():
        mode = stat.S_IMODE(os.stat(cfg_path).st_mode)
        if mode == 0o600:
            pf.ok("config.json permissions", "0600")
        else:
            pf.fail("config.json permissions", f"expected 0600, got {oct(mode)}")
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        if cfg.get("api_key") in ("", None, "PUT-YOUR-KEY-HERE") and cfg.get("backend") != "claude_cli":
            pf.warn("API key", "placeholder in config.json (live LLM calls skipped)")
        else:
            pf.ok("API key", "configured")
    else:
        pf.fail("config.json missing", str(cfg_path))

    gitignore = ROOT / ".gitignore"
    if gitignore.is_file() and "config.json" in gitignore.read_text(encoding="utf-8") and "tokens/" in gitignore.read_text(encoding="utf-8"):
        pf.ok(".gitignore", "covers config.json* and OAuth tokens/")
    else:
        pf.fail(".gitignore", "missing config.json rule")

    # 2. Indexer & graph-data.js
    build_proc = subprocess.run([sys.executable, str(ROOT / "build.py")], capture_output=True, text=True)
    if build_proc.returncode == 0:
        pf.ok("build.py", build_proc.stdout.strip())
    else:
        pf.fail("build.py", build_proc.stderr.strip())

    graph_js = (ROOT / "viewer" / "graph-data.js").read_text(encoding="utf-8")
    graph_data = json.loads(graph_js.split("const GRAPH = ", 1)[1].rstrip(";\n"))
    nodes = graph_data.get("nodes", [])
    links = graph_data.get("links", [])
    if len(nodes) >= 25 and all(n.get("id") == i for i, n in enumerate(nodes)):
        pf.ok("Graph schema", f"{len(nodes)} nodes (id==index), {len(links)} links")
    else:
        pf.fail("Graph schema", "node count < 25 or id != index")

    # 3. Live server checks (isolated port so a user server on 4700 is untouched)
    env = {**os.environ, "JARVIS_PORT": str(PREFLIGHT_PORT)}
    srv = subprocess.Popen(
        [sys.executable, str(ROOT / "server.py")],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    time.sleep(0.6)
    created_capture: Path | None = None
    try:
        # Serve viewer/index.html & assets
        assets = ["/", "/graph-data.js", "/js/galaxy.js", "/js/panel.js", "/js/voice.js", "/js/strip.js", "/js/chat.js"]
        for asset in assets:
            with urllib.request.urlopen(BASE_URL + asset, timeout=5) as r:
                body = r.read().decode("utf-8")
                if "PUT-YOUR-KEY-HERE" in body or "sk-ant-" in body:
                    pf.fail(f"Secret leak check ({asset})", "key string found in served asset")
                    break
        else:
            pf.ok("Viewer assets & secret isolation", f"all {len(assets)} assets 200 OK, zero secrets")

        # Path traversal & foreign Origin
        for bad in ["/config.json", "/../config.json", "/../server.py"]:
            try:
                urllib.request.urlopen(BASE_URL + bad, timeout=5)
                pf.fail("Path traversal guard", f"{bad} unexpectedly succeeded")
                break
            except urllib.error.HTTPError as e:
                if e.code not in (403, 404):
                    pf.fail("Path traversal guard", f"{bad} returned {e.code}")
                    break
        else:
            pf.ok("Path traversal guard", "all probes blocked (403/404)")

        try:
            post_json("/chat", {"question": "hi"}, origin="http://evil.example")
            pf.fail("Origin check", "foreign Origin was not refused")
        except urllib.error.HTTPError as e:
            if e.code == 403:
                pf.ok("Origin check", "foreign Origin refused (403)")
            else:
                pf.fail("Origin check", f"unexpected status {e.code}")

        # /chat RAG & small talk (tolerate 502 when API key is missing/broken — verify pipeline)
        try:
            status, chat_res = post_json("/chat", {"question": "What are our retainer pricing tiers?", "session_id": "pf"})
        except urllib.error.HTTPError as e:
            status = e.code
            try:
                chat_res = json.loads(e.read().decode("utf-8", errors="replace"))
            except Exception:
                chat_res = {"error": str(e)}
        if status == 200 and isinstance(chat_res.get("nodes"), list) and len(chat_res["nodes"]) > 0:
            pf.ok("POST /chat RAG", f"returned {len(chat_res['nodes'])} source nodes")
        elif status == 502 and isinstance(chat_res.get("nodes"), list) and len(chat_res["nodes"]) > 0:
            pf.ok("POST /chat RAG pipeline", f"retrieval returned {len(chat_res['nodes'])} nodes (LLM upstream error, expected without valid key)")
        else:
            pf.fail("POST /chat RAG", f"status={status} body={str(chat_res)[:200]}")

        try:
            status, st_res = post_json("/chat", {"question": "tell me a joke", "session_id": "pf"})
        except urllib.error.HTTPError as e:
            status = e.code
            try:
                st_res = json.loads(e.read().decode("utf-8", errors="replace"))
            except Exception:
                st_res = {"error": str(e)}
        if (status == 200 or status == 502) and st_res.get("nodes") == []:
            pf.ok("Small-talk camera guard", "nodes == []")
        else:
            pf.fail("Small-talk camera guard", str(st_res))

        # /model swap + exact-id refusal + reset
        status, sw_res = post_json("/model", {"model": "astra"})
        if status == 200 and sw_res.get("model") == "openai/gpt-6-astra":
            pf.ok("POST /model swap", "astra -> openai/gpt-6-astra")
        else:
            pf.fail("POST /model swap", str(sw_res))

        try:
            post_json("/model", {"model": "opus 6"})
            pf.fail("POST /model refusal", "unknown 'opus 6' should fail")
        except urllib.error.HTTPError as e:
            if e.code == 400:
                pf.ok("POST /model refusal", "unknown 'opus 6' refused (400)")
            else:
                pf.fail("POST /model refusal", f"unexpected status {e.code}")
        post_json("/model", {"reset": True})  # 200 expected, ignore result

        # /see validation
        try:
            post_json("/see", {"image": "", "question": "what is this?"})
            pf.fail("POST /see empty frame", "empty frame should fail")
        except urllib.error.HTTPError as e:
            if e.code == 400:
                pf.ok("POST /see empty frame guard", "refused (400)")
            else:
                pf.fail("POST /see empty frame guard", f"unexpected status {e.code}")

        # /reflex/diag & /reflex/log
        with urllib.request.urlopen(BASE_URL + "/reflex/diag", timeout=5) as r:
            rdiag = json.loads(r.read().decode("utf-8"))
            if rdiag.get("healthy") and rdiag.get("total_calls", 0) >= 1:
                pf.ok("GET /reflex/diag", f"{rdiag['total_calls']} calls logged")
            else:
                pf.fail("GET /reflex/diag", str(rdiag))

        # /remember Total Recall + immediate searchability
        status, rem_res = post_json("/remember", {"text": "remember that preflight verification note for Northstar"})
        if status == 200 and rem_res.get("ok") and rem_res.get("path"):
            created_capture = ROOT / "notes" / rem_res["path"]
            # search may 502 if LLM is unconfigured, but nodes list should still contain the new note
            try:
                s2, search_res = post_json("/chat", {"question": "preflight verification note", "session_id": "pf"})
            except urllib.error.HTTPError as e:
                try:
                    search_res = json.loads(e.read().decode("utf-8", errors="replace"))
                except Exception:
                    search_res = {}
            if rem_res["node"]["id"] in search_res.get("nodes", []):
                pf.ok("POST /remember Total Recall", f"created {rem_res['path']} & searchable immediately")
            else:
                pf.fail("POST /remember Total Recall", "created note not found in next /chat query")
        else:
            pf.fail("POST /remember Total Recall", str(rem_res))
    finally:
        srv.terminate()
        srv.wait()
        if created_capture and created_capture.exists():
            created_capture.unlink()
            subprocess.run([sys.executable, str(ROOT / "build.py")], capture_output=True)

    # 4. JS syntax checks
    js_files = [str(p) for p in sorted((ROOT / "viewer" / "js").glob("*.js"))]
    node_chk = subprocess.run(["node", "--check", *js_files], capture_output=True, text=True)
    if node_chk.returncode == 0:
        pf.ok("JS syntax check", f"{len(js_files)} files valid")
    else:
        pf.fail("JS syntax check", node_chk.stderr.strip())

    js_tests = sorted((ROOT / "tests").glob("test_*.js"))
    if js_tests:
        node_tests = subprocess.run(
            ["node", "--test", *[str(path) for path in js_tests]],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        if node_tests.returncode == 0:
            pf.ok("Browser behavior tests", node_tests.stdout.strip().splitlines()[-1])
        else:
            pf.fail("Browser behavior tests", (node_tests.stderr or node_tests.stdout).strip()[-500:])

    print(f"\nSummary: {pf.passed} pass, {pf.failed} fail, {pf.warned} warn")
    return 0 if pf.failed == 0 else 1


def run_safe_preflight() -> int:
    """Run offline checks without modifying the vault or contacting model providers."""
    from http.server import ThreadingHTTPServer

    from core.indexer import build_graph
    import server as server_module

    pf = Preflight()
    cfg_path = ROOT / "config.json"
    if cfg_path.is_file():
        mode = stat.S_IMODE(os.stat(cfg_path).st_mode)
        if mode == 0o600:
            pf.ok("config.json permissions", "0600")
        else:
            pf.fail("config.json permissions", f"expected 0600, got {oct(mode)}")
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            if not isinstance(cfg, dict):
                raise ValueError("configuration root must be an object")
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            pf.fail("config.json validation", str(exc))
    else:
        pf.warn("config.json", "not present; chat providers are not configured")

    gitignore = ROOT / ".gitignore"
    if gitignore.is_file() and "config.json" in gitignore.read_text(encoding="utf-8"):
        pf.ok(".gitignore", "covers config.json*")
    else:
        pf.fail(".gitignore", "missing config.json rule")

    notes_dir = ROOT / "notes"
    graph_path = ROOT / "viewer" / "graph-data.js"
    note_files = list(notes_dir.rglob("*.md")) if notes_dir.is_dir() else []
    if not note_files:
        pf.warn("Graph freshness", "skipped; private note data is not included in this source checkout")
    else:
        try:
            if not graph_path.is_file():
                raise FileNotFoundError("generated graph is missing; run build.py explicitly")
            graph = build_graph(notes_dir)
            graph_js = graph_path.read_text(encoding="utf-8")
            marker = "const GRAPH = "
            if marker not in graph_js:
                raise ValueError("generated graph marker is missing")
            stored_graph = json.loads(graph_js.split(marker, 1)[1].rstrip(";\n"))
            if graph != stored_graph:
                pf.fail("Graph freshness", "graph-data.js differs from the current notes; run build.py explicitly")
            elif len(graph["nodes"]) >= 25 and all(node.get("id") == i for i, node in enumerate(graph["nodes"])):
                pf.ok("Graph schema and freshness", f"{len(graph['nodes'])} nodes, {len(graph['links'])} links")
            else:
                pf.fail("Graph schema", "node count < 25 or node ids do not match array indexes")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            pf.fail("Graph validation", str(exc))

    tests = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if tests.returncode == 0:
        pf.ok("Offline unit tests", tests.stderr.strip().splitlines()[-1] if tests.stderr.strip() else "passed")
    else:
        pf.fail("Offline unit tests", (tests.stderr or tests.stdout).strip()[-500:])

    js_files = [str(path) for path in sorted((ROOT / "viewer" / "js").glob("*.js"))]
    node_chk = subprocess.run(["node", "--check", *js_files], capture_output=True, text=True)
    if node_chk.returncode == 0:
        pf.ok("JS syntax check", f"{len(js_files)} files valid")
    else:
        pf.fail("JS syntax check", node_chk.stderr.strip())

    js_tests = sorted((ROOT / "tests").glob("test_*.js"))
    if js_tests:
        node_tests = subprocess.run(
            ["node", "--test", *[str(path) for path in js_tests]],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        if node_tests.returncode == 0:
            pf.ok("Browser behavior tests", node_tests.stdout.strip().splitlines()[-1])
        else:
            pf.fail("Browser behavior tests", (node_tests.stderr or node_tests.stdout).strip()[-500:])

    assets = ["/", "/graph-data.js", "/js/chat.js", "/js/focus.js", "/js/galaxy.js", "/js/google-drafts.js", "/js/google-read.js", "/js/local-voice.js", "/js/memory.js", "/js/strip.js", "/js/telegram.js", "/js/voice.js", "/js/workflows.js"]
    fixture = tempfile.TemporaryDirectory(prefix="jarvis-preflight-")
    fixture_root = Path(fixture.name)
    fixture_viewer = fixture_root / "viewer"
    fixture_notes = fixture_root / "notes"
    fixture_viewer.mkdir()
    fixture_notes.mkdir()
    for asset in assets:
        relative_path = "index.html" if asset == "/" else asset.lstrip("/")
        target = fixture_viewer / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        if relative_path == "graph-data.js":
            target.write_text('const GRAPH = {"nodes": [], "links": []};', encoding="utf-8")
        else:
            source = ROOT / "viewer" / relative_path
            if source.is_file():
                shutil.copyfile(source, target)

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server_module.JarvisHandler)
    port = httpd.server_address[1]
    original_hosts = server_module.ALLOWED_HOSTS
    original_origins = server_module.ALLOWED_ORIGINS
    original_viewer_dir = server_module.VIEWER_DIR
    original_notes_dir = server_module.NOTES_DIR
    server_module.ALLOWED_HOSTS = {f"127.0.0.1:{port}"}
    server_module.ALLOWED_ORIGINS = {f"http://127.0.0.1:{port}"}
    server_module.VIEWER_DIR = fixture_viewer
    server_module.NOTES_DIR = fixture_notes
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{port}"

    def request(path: str, payload: dict[str, Any] | None = None, origin: str | None = None) -> tuple[int, bytes]:
        headers: dict[str, str] = {}
        data = None
        method = "GET"
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
            headers["Origin"] = origin or base_url
            method = "POST"
        req = urllib.request.Request(base_url + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()

    try:
        asset_statuses = [request(asset)[0] for asset in assets]
        if all(status == 200 for status in asset_statuses):
            pf.ok("Viewer assets", f"{len(assets)} assets served")
        else:
            pf.fail("Viewer assets", str(asset_statuses))

        health_status, health_body = request("/healthz")
        health = json.loads(health_body) if health_status == 200 else {}
        health_checks = health.get("checks")
        if (
            health.get("status") == "ok"
            and health.get("providers_checked") is False
            and isinstance(health_checks, dict)
            and health_checks
            and all(value is True for value in health_checks.values())
        ):
            pf.ok("Local health endpoint", "viewer, notes, and graph are ready; providers were not probed")
        else:
            pf.fail("Local health endpoint", f"unexpected readiness status {health_status}")

        voice_status_code, voice_status_body = request("/voice/status")
        voice_status = json.loads(voice_status_body) if voice_status_code == 200 else {}
        if (
            set(voice_status) == {"ready", "worker_running", "worker_state_available", "supported_languages"}
            and isinstance(voice_status.get("ready"), bool)
            and isinstance(voice_status.get("worker_running"), bool)
            and isinstance(voice_status.get("worker_state_available"), bool)
            and _valid_voice_language_profile(voice_status.get("supported_languages"))
        ):
            pf.ok("Local voice status privacy", "readiness and verified language codes only; no token, path, or audio is served")
        else:
            pf.fail("Local voice status privacy", f"unexpected status {voice_status_code}")

        traversal_statuses = [request(path)[0] for path in ("/config.json", "/../config.json", "/../server.py")]
        if all(status in (403, 404) for status in traversal_statuses):
            pf.ok("Path traversal guard", "all probes blocked")
        else:
            pf.fail("Path traversal guard", str(traversal_statuses))

        status, _ = request("/triage", {"cards": []}, origin="http://invalid.example")
        if status == 403:
            pf.ok("Origin guard", "foreign Origin refused")
        else:
            pf.fail("Origin guard", f"expected 403, got {status}")

        status, _ = request("/chat", {"question": "offline validation", "session_id": "x" * 129})
        if status == 400:
            pf.ok("Chat input bound", "overlong session ID rejected before provider access")
        else:
            pf.fail("Chat input bound", f"expected 400, got {status}")

        status, _ = request("/see", {"image": ""})
        if status == 400:
            pf.ok("Sight input guard", "empty frame rejected")
        else:
            pf.fail("Sight input guard", f"expected 400, got {status}")

        status, focus_body = request("/focus", {"action": "start", "duration_minutes": 1, "topic": "preflight"})
        focus = json.loads(focus_body) if status == 200 else {}
        if status == 200 and focus.get("state") == "active":
            for action, expected in (("pause", "paused"), ("resume", "active"), ("abort", "aborted")):
                status, focus_body = request("/focus", {"action": action})
                focus = json.loads(focus_body) if status == 200 else {}
                if status != 200 or focus.get("state") != expected:
                    pf.fail("Focus timer transitions", f"{action} returned unexpected status/state")
                    break
            else:
                pf.ok("Focus timer transitions", "start/pause/resume/end work in memory")
        else:
            pf.fail("Focus timer start", f"unexpected status {status}")

        status, manifest_body = request("/agents")
        if status == 200:
            pf.ok("Agent manifest", "configuration parsed; no provider called")
        elif status == 503:
            pf.warn("Agent manifest", "configuration needs attention; no provider called")
        else:
            pf.fail("Agent manifest", f"unexpected status {status}")

        tools_status, tools_body = request("/tools")
        tool_manifest: dict[str, Any] = {}
        if tools_status == 200:
            tool_manifest = json.loads(tools_body)
            ids = [tool.get("id") for tool in tool_manifest.get("tools", [])]
            if (
                len(ids) == len(set(ids))
                and "google.gmail.create_draft" in ids
                and "google.gmail.create_draft_from_plan" in ids
                and "google.gmail.search" in ids
                and "google.calendar.list_events" in ids
                and "telegram.send_message" in ids
                and "jarvis.vault.search" in ids
            ):
                telegram_tool = next(tool for tool in tool_manifest["tools"] if tool["id"] == "telegram.send_message")
                if (
                    telegram_tool.get("risk_class") == "external_write"
                    and telegram_tool.get("approval_required") is True
                    and telegram_tool.get("workflow_allowed") is True
                ):
                    pf.ok("Tool registry", f"{len(ids)} registered tool(s); no handlers run")
                else:
                    pf.fail("Tool registry", "Telegram send tool is missing its write approval policy")
            else:
                pf.fail("Tool registry", "tool manifest is missing or contains duplicate IDs")
        else:
            pf.fail("Tool registry", f"unexpected status {tools_status}")

        google_status_code, google_body = request("/google/oauth/status")
        if google_status_code == 200:
            google_status = json.loads(google_body)
            if set(google_status) == {"connected", "scope", "draft_only"} and google_status.get("draft_only") is True:
                pf.ok("Gmail scope/status", "draft-only status; no token values exposed")
            else:
                pf.fail("Gmail scope/status", "unexpected public status payload")
        else:
            pf.fail("Gmail scope/status", f"unexpected status {google_status_code}")

        read_google_status_code, read_google_body = request("/google/readonly/oauth/status")
        if read_google_status_code == 200:
            read_google_status = json.loads(read_google_body)
            expected_scopes = [
                "https://www.googleapis.com/auth/gmail.readonly",
                "https://www.googleapis.com/auth/calendar.readonly",
            ]
            if (
                set(read_google_status) == {"connected", "scopes", "read_only"}
                and isinstance(read_google_status.get("connected"), bool)
                and read_google_status.get("scopes") == expected_scopes
                and read_google_status.get("read_only") is True
            ):
                pf.ok("Google read-only scope/status", "separate Gmail/Calendar scopes; no tokens exposed")
            else:
                pf.fail("Google read-only scope/status", "unexpected public status payload")
        else:
            pf.fail("Google read-only scope/status", f"unexpected status {read_google_status_code}")

        telegram_status_code, telegram_status_body = request("/telegram/status")
        if telegram_status_code == 200:
            telegram_status = json.loads(telegram_status_body)
            if (
                isinstance(telegram_status.get("configured"), bool)
                and set(telegram_status).issubset({"configured", "destination_hint", "error"})
                and "token" not in telegram_status
                and "bot_token" not in telegram_status
            ):
                pf.ok("Telegram status privacy", "configuration state only; no token value exposed")
            else:
                pf.fail("Telegram status privacy", "unexpected public status payload")
        else:
            pf.fail("Telegram status privacy", f"unexpected status {telegram_status_code}")

        voice_status_code, voice_status_body = request("/voice/status")
        voice_status = json.loads(voice_status_body) if voice_status_code == 200 else {}
        if (
            set(voice_status) == {"ready", "worker_running", "worker_state_available", "supported_languages"}
            and all(isinstance(voice_status.get(key), bool) for key in ("ready", "worker_running", "worker_state_available"))
            and _valid_voice_language_profile(voice_status.get("supported_languages"))
        ):
            pf.ok("Local voice status privacy", "worker readiness and language codes only; no token or model path exposed")
        else:
            pf.fail("Local voice status privacy", f"unexpected status {voice_status_code}")

        memory_status_code, memory_body = request("/memory/status")
        if memory_status_code == 200:
            memory_status = json.loads(memory_body)
            if (
                isinstance(memory_status.get("enabled"), bool)
                and isinstance(memory_status.get("secure_keyring_backend_supported"), bool)
                and memory_status.get("encrypted_at_rest") is True
            ):
                pf.ok("Encrypted memory status", "no memory payload or key returned")
            else:
                pf.fail("Encrypted memory status", "unexpected public status fields")
        else:
            pf.fail("Encrypted memory status", f"unexpected status {memory_status_code}")

        gmail_tool_enabled = any(
            tool.get("id") == "google.gmail.create_draft" and tool.get("enabled")
            for tool in tool_manifest.get("tools", [])
        ) if tools_status == 200 else False
        if gmail_tool_enabled:
            pf.warn("Gmail draft preview", "skipped because the tool is enabled and preview creation emits an audit record")
        else:
            status, preview_body = request(
                "/google/drafts",
                {"action": "preview", "to": "preflight@example.invalid", "subject": "Offline preview", "body": "Not sent"},
            )
        if not gmail_tool_enabled and status == 200:
            preview_result = json.loads(preview_body)
            if preview_result.get("preview", {}).get("to") == "preflight@example.invalid":
                pf.ok("Gmail draft preview", "preview does not contact Google or create a draft")
            else:
                pf.fail("Gmail draft preview", "preview response did not match request")
        elif not gmail_tool_enabled:
            pf.fail("Gmail draft preview", f"unexpected status {status}")

        if tools_status == 200 and not any(tool.get("enabled") for tool in tool_manifest.get("tools", [])):
            workflow_status, _workflow_body = request(
                "/workflows/plan",
                {"task": "Search the local vault."},
            )
            if workflow_status == 403:
                pf.ok("Workflow default deny", "no enabled tools; planner/provider was not called")
            else:
                pf.fail("Workflow default deny", f"expected 403, got {workflow_status}")
        else:
            pf.warn("Workflow planning probe", "skipped because tools are enabled; a plan request calls the configured model")

        status, log_body = request("/reflex/log?n=100")
        if status == 200:
            entries = json.loads(log_body).get("entries", [])
            if all("utterance" not in entry for entry in entries):
                pf.ok("Reflex log privacy", "raw utterance fields are not served")
            else:
                pf.fail("Reflex log privacy", "a raw utterance field was returned")
        else:
            pf.fail("Reflex log privacy", f"unexpected status {status}")

    finally:
        httpd.shutdown()
        thread.join(timeout=5)
        httpd.server_close()
        server_module.ALLOWED_HOSTS = original_hosts
        server_module.ALLOWED_ORIGINS = original_origins
        server_module.VIEWER_DIR = original_viewer_dir
        server_module.NOTES_DIR = original_notes_dir
        fixture.cleanup()

    print("Safe mode made no provider requests and did not write to the notes vault or generated graph.")
    print(f"\nSummary: {pf.passed} pass, {pf.failed} fail, {pf.warned} warn")
    return 0 if pf.failed == 0 else 1

def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Run safe offline checks; --live opts into side-effecting checks")
    parser.add_argument(
        "--live",
        action="store_true",
        help="run the legacy end-to-end checks, which can call providers and temporarily modify notes/graph data",
    )
    args = parser.parse_args()
    if args.live:
        print("WARNING: live preflight may call configured providers and modify notes/graph data temporarily.")
        return run_live_preflight()
    return run_safe_preflight()


if __name__ == "__main__":
    raise SystemExit(main())
