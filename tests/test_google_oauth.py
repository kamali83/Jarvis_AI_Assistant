from __future__ import annotations

import base64
import hashlib
import json
import os
import stat
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest.mock import patch

from channels.google.oauth import (
    CALENDAR_READONLY_SCOPE,
    GMAIL_COMPOSE_SCOPE,
    GMAIL_READONLY_SCOPE,
    GOOGLE_READONLY_SCOPES,
    GoogleOAuth,
    GoogleOAuthError,
    PrivateTokenStore,
)


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self) -> bytes:
        return self.payload


class GoogleOAuthTests(unittest.TestCase):
    def test_read_only_google_scopes_use_an_independent_callback_and_token_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            token_path = Path(temp_dir) / "tokens" / "google-readonly.json"
            store = PrivateTokenStore(token_path)
            callback_path = "/google/readonly/oauth/callback"
            redirect = f"http://127.0.0.1:4700{callback_path}"
            oauth = GoogleOAuth(
                store,
                client_id=lambda: "client-id",
                scopes=GOOGLE_READONLY_SCOPES,
                callback_path=callback_path,
                connection_label="Google read-only access",
            )
            authorization_url = oauth.begin(redirect)
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(authorization_url).query)
            state = query["state"][0]

            self.assertEqual(query["scope"], [f"{GMAIL_READONLY_SCOPE} {CALENDAR_READONLY_SCOPE}"])
            self.assertNotIn(GMAIL_COMPOSE_SCOPE, query["scope"][0])
            with patch(
                "channels.google.oauth.urllib.request.urlopen",
                return_value=FakeResponse({
                    "access_token": "read-access",
                    "refresh_token": "read-refresh",
                    "expires_in": 3600,
                    "token_type": "Bearer",
                }),
            ):
                oauth.exchange_callback(state, "read-code", redirect)

            saved = store.load()
            self.assertEqual(saved["scope"], f"{GMAIL_READONLY_SCOPE} {CALENDAR_READONLY_SCOPE}")
            self.assertEqual(oauth.status(), {
                "connected": True,
                "scopes": [GMAIL_READONLY_SCOPE, CALENDAR_READONLY_SCOPE],
                "read_only": True,
            })
            with self.assertRaisesRegex(GoogleOAuthError, "configured local JARVIS callback"):
                oauth.exchange_callback("unknown-state", "code", "http://127.0.0.1:4700/google/oauth/callback")

    def test_connector_refuses_tokens_with_mismatched_scopes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            store = PrivateTokenStore(Path(temp_dir) / "tokens.json")
            store.save({
                "access_token": "wrong-scope-access",
                "refresh_token": "wrong-scope-refresh",
                "expires_at": 9999999999,
                "scope": GMAIL_COMPOSE_SCOPE,
            })
            readonly = GoogleOAuth(
                store,
                client_id=lambda: "client-id",
                scopes=GOOGLE_READONLY_SCOPES,
                callback_path="/google/readonly/oauth/callback",
            )
            with self.assertRaisesRegex(GoogleOAuthError, "scopes do not match"):
                readonly.status()
            with self.assertRaisesRegex(GoogleOAuthError, "scopes do not match"):
                readonly.access_token()

    def test_pkce_callback_stores_refresh_token_with_private_permissions(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            token_path = Path(temp_dir) / "tokens" / "google.json"
            store = PrivateTokenStore(token_path)
            oauth = GoogleOAuth(store, client_id=lambda: "client-id")
            redirect = "http://127.0.0.1:4700/google/oauth/callback"
            authorization_url = oauth.begin(redirect)
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(authorization_url).query)
            state = query["state"][0]
            verifier = oauth._pending[state][0]
            expected_challenge = base64.urlsafe_b64encode(
                hashlib.sha256(verifier.encode("ascii")).digest()
            ).decode("ascii").rstrip("=")

            self.assertEqual(query["scope"], [GMAIL_COMPOSE_SCOPE])
            self.assertEqual(query["code_challenge_method"], ["S256"])
            self.assertEqual(query["code_challenge"], [expected_challenge])
            self.assertNotIn("send", query["scope"][0])

            with patch(
                "channels.google.oauth.urllib.request.urlopen",
                return_value=FakeResponse({
                    "access_token": "test-access",
                    "refresh_token": "test-refresh",
                    "expires_in": 3600,
                    "token_type": "Bearer",
                }),
            ) as urlopen:
                oauth.exchange_callback(state, "authorization-code", redirect)

            form = urllib.parse.parse_qs(urlopen.call_args.args[0].data.decode("ascii"))
            self.assertEqual(form["code_verifier"], [verifier])
            self.assertEqual(form["redirect_uri"], [redirect])
            self.assertEqual(PrivateTokenStore(token_path).load()["refresh_token"], "test-refresh")
            self.assertEqual(stat.S_IMODE(token_path.stat().st_mode), 0o600)
            self.assertEqual(oauth.status(), {
                "connected": True,
                "scope": GMAIL_COMPOSE_SCOPE,
                "draft_only": True,
            })

    def test_rejects_state_replay_without_token_exchange(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            oauth = GoogleOAuth(PrivateTokenStore(Path(temp_dir) / "tokens.json"), client_id=lambda: "client")
            with self.assertRaisesRegex(GoogleOAuthError, "invalid or expired"):
                oauth.exchange_callback("unknown-state", "code", "http://127.0.0.1:4700/google/oauth/callback")

    def test_expired_state_is_rejected(self) -> None:
        now = [10.0]
        with tempfile.TemporaryDirectory() as temp_dir:
            oauth = GoogleOAuth(
                PrivateTokenStore(Path(temp_dir) / "tokens.json"),
                client_id=lambda: "client",
                monotonic=lambda: now[0],
            )
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(
                oauth.begin("http://127.0.0.1:4700/google/oauth/callback")
            ).query)
            now[0] += 601
            with self.assertRaisesRegex(GoogleOAuthError, "invalid or expired"):
                oauth.exchange_callback(
                    query["state"][0], "code", "http://127.0.0.1:4700/google/oauth/callback"
                )

    def test_refreshes_expired_access_token_and_keeps_refresh_token(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            token_path = Path(temp_dir) / "tokens.json"
            store = PrivateTokenStore(token_path)
            store.save({
                "access_token": "expired-access",
                "refresh_token": "long-lived-refresh",
                "expires_at": 1,
                "scope": GMAIL_COMPOSE_SCOPE,
            })
            oauth = GoogleOAuth(store, client_id=lambda: "client", clock=lambda: 100)
            with patch(
                "channels.google.oauth.urllib.request.urlopen",
                return_value=FakeResponse({"access_token": "fresh-access", "expires_in": 3600}),
            ) as urlopen:
                self.assertEqual(oauth.access_token(), "fresh-access")

            form = urllib.parse.parse_qs(urlopen.call_args.args[0].data.decode("ascii"))
            self.assertEqual(form["refresh_token"], ["long-lived-refresh"])
            self.assertEqual(PrivateTokenStore(token_path).load()["refresh_token"], "long-lived-refresh")

    def test_refuses_insecure_token_file_mode(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            token_path = Path(temp_dir) / "tokens.json"
            token_path.write_text("{}", encoding="utf-8")
            os.chmod(token_path, 0o640)
            with self.assertRaisesRegex(GoogleOAuthError, "0600"):
                PrivateTokenStore(token_path).load()

    def test_private_token_store_deletes_only_private_regular_token_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            token_path = Path(temp_dir) / "tokens.json"
            store = PrivateTokenStore(token_path)
            store.save({"refresh_token": "test-token"})
            store.delete()
            self.assertFalse(token_path.exists())
            store.delete()


if __name__ == "__main__":
    unittest.main()
