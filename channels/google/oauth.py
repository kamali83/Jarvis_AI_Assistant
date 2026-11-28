"""Loopback OAuth 2.0 authorization-code + PKCE for narrowly scoped Google access."""

from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import secrets
import stat
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from threading import Lock
from typing import Any, Callable

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
GMAIL_COMPOSE_SCOPE = "https://www.googleapis.com/auth/gmail.compose"
GMAIL_READONLY_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
CALENDAR_READONLY_SCOPE = "https://www.googleapis.com/auth/calendar.readonly"
GOOGLE_READONLY_SCOPES = (GMAIL_READONLY_SCOPE, CALENDAR_READONLY_SCOPE)
ALLOWED_SCOPES = {GMAIL_COMPOSE_SCOPE, GMAIL_READONLY_SCOPE, CALENDAR_READONLY_SCOPE}
TOKEN_TIMEOUT_S = 12.0
OAUTH_STATE_TTL_S = 600.0
MAX_PENDING_STATES = 4


class GoogleOAuthError(RuntimeError):
    """A Google authorization or token operation failed safely."""


class PrivateTokenStore:
    """Persist the minimum OAuth token material to a private local file."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = Lock()

    def load(self) -> dict[str, Any] | None:
        with self._lock:
            if self.path.parent.is_symlink():
                raise GoogleOAuthError("Token directory must not be a symbolic link")
            if not self.path.exists():
                return None
            if self.path.is_symlink():
                raise GoogleOAuthError("Token file must not be a symbolic link")
            mode = stat.S_IMODE(self.path.stat().st_mode)
            if mode != 0o600:
                raise GoogleOAuthError("Token file permissions must be 0600")
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise GoogleOAuthError("Token file is unreadable or malformed") from exc
            if not isinstance(data, dict):
                raise GoogleOAuthError("Token file must contain an object")
            return data

    def save(self, data: dict[str, Any]) -> None:
        parent = self.path.parent
        try:
            parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            if parent.is_symlink() or self.path.is_symlink():
                raise GoogleOAuthError("Token path must not contain symbolic links")
            os.chmod(parent, 0o700)
            fd, temp_name = tempfile.mkstemp(prefix=".google-oauth-", dir=parent)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as stream:
                    os.fchmod(stream.fileno(), 0o600)
                    json.dump(data, stream, separators=(",", ":"))
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temp_name, self.path)
                os.chmod(self.path, 0o600)
            finally:
                if os.path.exists(temp_name):
                    os.unlink(temp_name)
        except GoogleOAuthError:
            raise
        except OSError as exc:
            raise GoogleOAuthError("Token could not be stored securely") from exc

    def delete(self) -> None:
        with self._lock:
            parent = self.path.parent
            if parent.is_symlink() or self.path.is_symlink():
                raise GoogleOAuthError("Token path must not contain symbolic links")
            if not self.path.exists():
                return
            try:
                if stat.S_IMODE(self.path.stat().st_mode) != 0o600:
                    raise GoogleOAuthError("Token file permissions must be 0600")
                self.path.unlink()
            except GoogleOAuthError:
                raise
            except OSError as exc:
                raise GoogleOAuthError("Token could not be removed securely") from exc


class GoogleOAuth:
    """Manage ephemeral PKCE state and refreshable tokens for configured scopes."""

    def __init__(
        self,
        token_store: PrivateTokenStore,
        client_id: Callable[[], str] | None = None,
        client_secret: Callable[[], str] | None = None,
        clock: Callable[[], float] = time.time,
        monotonic: Callable[[], float] = time.monotonic,
        scopes: tuple[str, ...] = (GMAIL_COMPOSE_SCOPE,),
        callback_path: str = "/google/oauth/callback",
        connection_label: str = "Gmail",
    ) -> None:
        if not scopes or len(set(scopes)) != len(scopes) or any(scope not in ALLOWED_SCOPES for scope in scopes):
            raise ValueError("Google OAuth scopes must be unique and explicitly allowlisted")
        if not callback_path.startswith("/google/") or "?" in callback_path or "#" in callback_path:
            raise ValueError("Google OAuth callback path is invalid")
        self._token_store = token_store
        self._client_id = client_id or (lambda: os.environ.get("JARVIS_GOOGLE_CLIENT_ID", "").strip())
        self._client_secret = client_secret or (lambda: os.environ.get("JARVIS_GOOGLE_CLIENT_SECRET", "").strip())
        self._clock = clock
        self._monotonic = monotonic
        self._scopes = scopes
        self._scope_text = " ".join(scopes)
        self._callback_path = callback_path
        self._connection_label = connection_label
        self._lock = Lock()
        self._pending: dict[str, tuple[str, float]] = {}

    def begin(self, redirect_uri: str) -> str:
        client_id = self._client_id()
        if not client_id:
            raise GoogleOAuthError("Set JARVIS_GOOGLE_CLIENT_ID before connecting Google")
        parsed = urllib.parse.urlsplit(redirect_uri)
        if (
            parsed.scheme != "http"
            or parsed.hostname not in {"127.0.0.1", "localhost"}
            or parsed.path != self._callback_path
            or parsed.query
            or parsed.fragment
        ):
            raise GoogleOAuthError("OAuth redirect must use the configured local JARVIS callback")

        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")
        state = secrets.token_urlsafe(32)
        now = self._monotonic()
        with self._lock:
            self._pending = {
                key: value for key, value in self._pending.items() if value[1] > now
            }
            if len(self._pending) >= MAX_PENDING_STATES:
                raise GoogleOAuthError("Too many pending Gmail authorization attempts")
            self._pending[state] = (verifier, now + OAUTH_STATE_TTL_S)

        params = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": self._scope_text,
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        return f"{AUTHORIZE_URL}?{urllib.parse.urlencode(params)}"

    def exchange_callback(self, state: str, code: str, redirect_uri: str) -> None:
        if not state or len(state) > 256 or not code or len(code) > 4096:
            raise GoogleOAuthError("OAuth callback parameters are invalid")
        parsed = urllib.parse.urlsplit(redirect_uri)
        if (
            parsed.scheme != "http"
            or parsed.hostname not in {"127.0.0.1", "localhost"}
            or parsed.path != self._callback_path
            or parsed.query
            or parsed.fragment
        ):
            raise GoogleOAuthError("OAuth redirect must use the configured local JARVIS callback")
        with self._lock:
            pending = self._pending.pop(state, None)
        if pending is None or pending[1] <= self._monotonic():
            raise GoogleOAuthError("OAuth state is invalid or expired; start a new connection")

        fields = {
            "client_id": self._client_id(),
            "code": code,
            "code_verifier": pending[0],
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
        }
        secret = self._client_secret()
        if secret:
            fields["client_secret"] = secret
        token_data = self._post_token(fields)
        old = self._token_store.load()
        refresh_token = token_data.get("refresh_token") or (old or {}).get("refresh_token")
        if not isinstance(token_data.get("access_token"), str) or not token_data["access_token"]:
            raise GoogleOAuthError("Google did not return an access token")
        if not isinstance(refresh_token, str) or not refresh_token:
            raise GoogleOAuthError("Google returned no refresh token; revoke consent and reconnect")
        expires_in = self._valid_expires_in(token_data.get("expires_in"))
        self._token_store.save({
            "access_token": token_data["access_token"],
            "refresh_token": refresh_token,
            "expires_at": self._clock() + expires_in,
            "scope": self._scope_text,
            "token_type": str(token_data.get("token_type") or "Bearer"),
        })

    def cancel_callback(self, state: str) -> None:
        if not state or len(state) > 256:
            return
        with self._lock:
            self._pending.pop(state, None)

    def status(self) -> dict[str, Any]:
        tokens = self._token_store.load()
        if tokens and tokens.get("refresh_token") and tokens.get("scope") != self._scope_text:
            raise GoogleOAuthError("Stored Google token scopes do not match this connector; reconnect")
        connected = bool(tokens and isinstance(tokens.get("refresh_token"), str) and tokens["refresh_token"])
        if self._scopes == (GMAIL_COMPOSE_SCOPE,):
            return {"connected": connected, "scope": GMAIL_COMPOSE_SCOPE, "draft_only": True}
        return {"connected": connected, "scopes": list(self._scopes), "read_only": True}

    def access_token(self) -> str:
        with self._lock:
            tokens = self._token_store.load()
            if not tokens or not isinstance(tokens.get("refresh_token"), str):
                raise GoogleOAuthError(f"Connect {self._connection_label} before using Google tools")
            if tokens.get("scope") != self._scope_text:
                raise GoogleOAuthError("Stored Google token scopes do not match this connector; reconnect")
            if (
                isinstance(tokens.get("access_token"), str)
                and isinstance(tokens.get("expires_at"), (int, float))
                and tokens["expires_at"] > self._clock() + 60
            ):
                return tokens["access_token"]

            client_id = self._client_id()
            if not client_id:
                raise GoogleOAuthError("Set JARVIS_GOOGLE_CLIENT_ID before refreshing Google access")
            fields = {
                "client_id": client_id,
                "grant_type": "refresh_token",
                "refresh_token": tokens["refresh_token"],
            }
            secret = self._client_secret()
            if secret:
                fields["client_secret"] = secret
            refreshed = self._post_token(fields)
            if not isinstance(refreshed.get("access_token"), str) or not refreshed["access_token"]:
                raise GoogleOAuthError("Google did not return a refreshed access token")
            expires_in = self._valid_expires_in(refreshed.get("expires_in"))
            tokens["access_token"] = refreshed["access_token"]
            tokens["expires_at"] = self._clock() + expires_in
            tokens["scope"] = self._scope_text
            self._token_store.save(tokens)
            return tokens["access_token"]

    @staticmethod
    def _valid_expires_in(value: Any) -> int:
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value <= 0
        ):
            raise GoogleOAuthError("Google returned an invalid token expiry")
        return int(value)

    @staticmethod
    def _post_token(fields: dict[str, str]) -> dict[str, Any]:
        request = urllib.request.Request(
            TOKEN_URL,
            data=urllib.parse.urlencode(fields).encode("ascii"),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=TOKEN_TIMEOUT_S) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise GoogleOAuthError(f"Google token request failed (HTTP {exc.code})") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise GoogleOAuthError("Google token service is unavailable") from exc
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise GoogleOAuthError("Google token service returned invalid data") from exc
        if not isinstance(data, dict):
            raise GoogleOAuthError("Google token service returned invalid data")
        return data
