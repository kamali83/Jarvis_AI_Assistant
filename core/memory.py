"""Opt-in encrypted project memory with explicit user controls."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import stat
import time
from pathlib import Path
from threading import Lock
from typing import Any, Callable, Protocol

from brain.retrieval import score_notes

MEMORY_TYPES = {"semantic", "preference", "episode", "project", "lesson"}
DEFAULT_RETENTION_DAYS = 90
MIN_RETENTION_DAYS = 1
MAX_RETENTION_DAYS = 3650
MAX_MEMORY_TEXT_CHARS = 4000
MAX_MEMORY_ITEMS = 2000
MEMORY_KEY_SERVICE = "JARVIS encrypted memory"
SENSITIVE_CONTENT_RE = re.compile(
    r"(?i)(\b(?:password|passcode|secret|api[_ -]?key|ssn|social security|credit card|bank account)\b"
    r"|\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b"
    r"|\b(?:\+?\d[\d .()\-]{8,}\d)\b)"
)
ALLOWED_KEYRING_BACKENDS = (
    "keyring.backends.SecretService",
    "keyring.backends.kwallet",
    "keyring.backends.macOS",
    "keyring.backends.Windows",
)


class MemoryErrorBase(RuntimeError):
    """A memory store or encryption operation failed safely."""


class MemoryUnavailableError(MemoryErrorBase):
    """The approved OS key store or encryption dependency is unavailable."""


class MemoryConsentError(ValueError):
    """Explicit memory or sensitive-data consent is missing."""


class KeyProvider(Protocol):
    def available(self) -> bool: ...
    def get_or_create(self, create: bool) -> bytes: ...
    def delete(self) -> None: ...


class OSKeyringProvider:
    """Use a supported OS keyring backend; reject fail/file fallback backends."""

    def __init__(self, account: str, backend: Any | None = None) -> None:
        self._account = account
        self._injected_backend = backend

    def _backend(self) -> Any:
        if self._injected_backend is not None:
            return self._injected_backend
        try:
            import keyring

            backend = keyring.get_keyring()
        except Exception as exc:
            raise MemoryUnavailableError("A supported OS keyring is unavailable") from exc
        module = backend.__class__.__module__
        if not any(module == prefix or module.startswith(prefix + ".") for prefix in ALLOWED_KEYRING_BACKENDS):
            raise MemoryUnavailableError("A secure OS keyring is unavailable; plaintext fallback is refused")
        return backend

    def available(self) -> bool:
        try:
            backend = self._backend()
            priority = getattr(backend, "priority", 0)
            if not isinstance(priority, (int, float)) or priority <= 0:
                return False
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: F401
        except Exception:
            return False
        return True

    def get_or_create(self, create: bool) -> bytes:
        try:
            backend = self._backend()
            encoded = backend.get_password(MEMORY_KEY_SERVICE, self._account)
            if encoded is None:
                if not create:
                    raise MemoryUnavailableError("Memory encryption key is not initialized")
                from cryptography.hazmat.primitives.ciphers.aead import AESGCM

                encoded = base64.urlsafe_b64encode(AESGCM.generate_key(bit_length=256)).decode("ascii")
                backend.set_password(MEMORY_KEY_SERVICE, self._account, encoded)
            key = base64.urlsafe_b64decode(encoded.encode("ascii"))
            if len(key) != 32:
                raise MemoryUnavailableError("Memory encryption key is invalid")
            return key
        except MemoryUnavailableError:
            raise
        except Exception as exc:
            raise MemoryUnavailableError("OS keyring access failed; memory was not read or written") from exc

    def delete(self) -> None:
        try:
            backend = self._backend()
            backend.delete_password(MEMORY_KEY_SERVICE, self._account)
        except Exception as exc:
            if exc.__class__.__name__ != "PasswordDeleteError":
                raise MemoryUnavailableError("OS keyring deletion failed") from exc


class EncryptedMemoryStore:
    """SQLite metadata plus AES-GCM-encrypted memory payloads; no plaintext FTS index."""

    def __init__(
        self,
        path: Path,
        key_provider: KeyProvider,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._path = path
        self._keys = key_provider
        self._clock = clock or time.time
        self._lock = Lock()

    def _connect(self, create: bool = False) -> sqlite3.Connection | None:
        parent = self._path.parent
        if parent.is_symlink() or self._path.is_symlink():
            raise MemoryUnavailableError("Memory database paths must not be symbolic links")
        if not self._path.exists() and not create:
            return None
        try:
            parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            os.chmod(parent, 0o700)
            if not self._path.exists():
                fd = os.open(self._path, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
                os.close(fd)
            elif stat.S_IMODE(self._path.stat().st_mode) != 0o600:
                raise MemoryUnavailableError("Memory database permissions must be 0600")
            connection = sqlite3.connect(self._path, timeout=3.0)
            os.chmod(self._path, 0o600)
            connection.execute("PRAGMA journal_mode=DELETE")
            connection.execute("PRAGMA secure_delete=ON")
            connection.execute("PRAGMA synchronous=FULL")
            connection.execute(
                "CREATE TABLE IF NOT EXISTS memory_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
            )
            connection.execute(
                """CREATE TABLE IF NOT EXISTS memory_items (
                    id TEXT PRIMARY KEY,
                    project_tag TEXT NOT NULL,
                    memory_type TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    nonce BLOB NOT NULL,
                    ciphertext BLOB NOT NULL
                )"""
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS memory_project_time ON memory_items(project_tag, created_at DESC)"
            )
            return connection
        except MemoryUnavailableError:
            raise
        except (OSError, sqlite3.Error) as exc:
            raise MemoryUnavailableError("Encrypted memory database is unavailable") from exc

    @staticmethod
    def _default_settings() -> dict[str, Any]:
        return {
            "enabled": False,
            "retention_days": DEFAULT_RETENTION_DAYS,
            "allow_cloud_context": False,
        }

    def _settings(self, connection: sqlite3.Connection) -> dict[str, Any]:
        values = dict(connection.execute("SELECT key, value FROM memory_settings"))
        enabled_value = values.get("enabled", "0")
        cloud_value = values.get("allow_cloud_context", "0")
        if enabled_value not in {"0", "1"} or cloud_value not in {"0", "1"}:
            raise MemoryUnavailableError("Stored memory consent settings are invalid")
        try:
            retention_days = int(values.get("retention_days", str(DEFAULT_RETENTION_DAYS)))
        except ValueError as exc:
            raise MemoryUnavailableError("Stored memory retention setting is invalid") from exc
        settings = {
            "enabled": enabled_value == "1",
            "retention_days": retention_days,
            "allow_cloud_context": cloud_value == "1",
        }
        if not MIN_RETENTION_DAYS <= settings["retention_days"] <= MAX_RETENTION_DAYS:
            raise MemoryUnavailableError("Stored memory retention setting is invalid")
        return settings

    @staticmethod
    def _save_settings(connection: sqlite3.Connection, settings: dict[str, Any]) -> None:
        for key in ("enabled", "retention_days", "allow_cloud_context"):
            value = settings[key]
            encoded = "1" if value is True else "0" if value is False else str(value)
            connection.execute(
                "INSERT INTO memory_settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, encoded),
            )

    def settings(self) -> dict[str, Any]:
        with self._lock:
            connection: sqlite3.Connection | None = None
            try:
                connection = self._connect(create=False)
                if connection is None:
                    return self._default_settings()
                return self._settings(connection)
            except sqlite3.Error as exc:
                raise MemoryUnavailableError("Memory settings could not be read") from exc
            finally:
                if connection is not None:
                    connection.close()

    def set_settings(
        self,
        *,
        enabled: Any,
        retention_days: Any,
        allow_cloud_context: Any,
        consent: Any,
        cloud_consent: Any,
    ) -> dict[str, Any]:
        if not isinstance(enabled, bool) or not isinstance(allow_cloud_context, bool):
            raise MemoryConsentError("Memory settings must be booleans")
        if isinstance(retention_days, bool) or not isinstance(retention_days, int):
            raise MemoryConsentError("retention_days must be an integer")
        if not MIN_RETENTION_DAYS <= retention_days <= MAX_RETENTION_DAYS:
            raise MemoryConsentError(
                f"retention_days must be between {MIN_RETENTION_DAYS} and {MAX_RETENTION_DAYS}"
            )
        if enabled and consent is not True:
            raise MemoryConsentError("Explicit consent is required to enable persistent memory")
        if allow_cloud_context and cloud_consent is not True:
            raise MemoryConsentError("Separate consent is required before sending memories to cloud models")
        if enabled:
            if not self._keys.available():
                raise MemoryUnavailableError("A supported OS keyring and encryption library are required")
            self._keys.get_or_create(create=True)

        new_settings = {
            "enabled": enabled,
            "retention_days": retention_days,
            "allow_cloud_context": allow_cloud_context,
        }
        with self._lock:
            connection = self._connect(create=True)
            try:
                with connection:
                    self._save_settings(connection, new_settings)
                    self._purge_expired(connection, self._clock(), retention_days)
            finally:
                connection.close()
        return new_settings

    def status(self) -> dict[str, Any]:
        settings = self.settings()
        with self._lock:
            connection: sqlite3.Connection | None = None
            try:
                connection = self._connect(create=False)
                if connection is None:
                    count = 0
                else:
                    settings = self._settings(connection)
                    now = self._clock()
                    cutoff = now - settings["retention_days"] * 86400
                    count = int(connection.execute(
                        "SELECT COUNT(*) FROM memory_items WHERE expires_at > ? AND created_at > ?",
                        (now, cutoff),
                    ).fetchone()[0])
            except sqlite3.Error as exc:
                raise MemoryUnavailableError("Memory status could not be read") from exc
            finally:
                if connection is not None:
                    connection.close()
        return {
            **settings,
            "count": count,
            "secure_keyring_backend_supported": self._keys.available(),
            "encrypted_at_rest": True,
        }

    @staticmethod
    def validate_project_id(project_id: Any) -> str:
        if not isinstance(project_id, str):
            raise ValueError("project_id must be text")
        value = project_id.strip()
        if not value or len(value) > 100 or any(ord(char) < 32 for char in value):
            raise ValueError("project_id must contain 1..100 printable characters")
        return value

    @staticmethod
    def validate_memory(text: Any, memory_type: Any) -> tuple[str, str]:
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_MEMORY_TEXT_CHARS:
            raise ValueError(f"Memory text is required and must be at most {MAX_MEMORY_TEXT_CHARS} characters")
        if not isinstance(memory_type, str) or memory_type not in MEMORY_TYPES:
            raise ValueError(f"memory_type must be one of: {', '.join(sorted(MEMORY_TYPES))}")
        return text.strip(), memory_type

    @staticmethod
    def needs_sensitive_consent(text: str) -> bool:
        return bool(SENSITIVE_CONTENT_RE.search(text))

    @staticmethod
    def _project_tag(key: bytes, project_id: str) -> str:
        derived = hmac.new(key, b"jarvis-memory-project-tag-v1", hashlib.sha256).digest()
        return hmac.new(derived, project_id.encode("utf-8"), hashlib.sha256).hexdigest()

    @staticmethod
    def _aad(memory_id: str, project_tag: str, memory_type: str, created_at: float, expires_at: float) -> bytes:
        return f"v1|{memory_id}|{project_tag}|{memory_type}|{created_at:.6f}|{expires_at:.6f}".encode("utf-8")

    def _decrypt_rows(self, rows: list[tuple[Any, ...]], project_id: str) -> list[dict[str, Any]]:
        if not rows:
            return []
        key = self._keys.get_or_create(create=False)
        try:
            from cryptography.exceptions import InvalidTag
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        except ImportError as exc:
            raise MemoryUnavailableError("The cryptography package is required for memory access") from exc
        output: list[dict[str, Any]] = []
        for memory_id, project_tag, memory_type, created_at, expires_at, nonce, ciphertext in rows:
            expected_tag = self._project_tag(key, project_id)
            if not hmac.compare_digest(project_tag, expected_tag):
                continue
            aad = self._aad(memory_id, project_tag, memory_type, created_at, expires_at)
            try:
                plaintext = AESGCM(key).decrypt(nonce, ciphertext, aad)
                payload = json.loads(plaintext.decode("utf-8"))
            except (InvalidTag, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise MemoryUnavailableError("A memory record failed authentication and was not returned") from exc
            if not isinstance(payload, dict) or not isinstance(payload.get("text"), str):
                raise MemoryUnavailableError("An encrypted memory record is malformed")
            output.append({
                "id": memory_id,
                "project_id": project_id,
                "memory_type": memory_type,
                "text": payload["text"],
                "created_at": created_at,
                "expires_at": expires_at,
            })
        return output

    def _purge_expired(self, connection: sqlite3.Connection, now: float, retention_days: int) -> None:
        retention_cutoff = now - retention_days * 86400
        connection.execute(
            "DELETE FROM memory_items WHERE expires_at <= ? OR created_at <= ?",
            (now, retention_cutoff),
        )

    def save(
        self,
        *,
        project_id: Any,
        text: Any,
        memory_type: Any,
        confirm: Any,
        sensitive_consent: Any,
    ) -> dict[str, Any]:
        if confirm is not True:
            raise MemoryConsentError("Explicit confirmation is required to save a memory")
        clean_project = self.validate_project_id(project_id)
        clean_text, clean_type = self.validate_memory(text, memory_type)
        if self.needs_sensitive_consent(clean_text) and sensitive_consent is not True:
            raise MemoryConsentError("This memory appears sensitive; explicitly consent or remove sensitive details")
        with self._lock:
            connection = self._connect(create=True)
            try:
                settings = self._settings(connection)
                if not settings["enabled"]:
                    raise MemoryConsentError("Enable persistent memory before saving records")
                now = self._clock()
                self._purge_expired(connection, now, settings["retention_days"])
                count = int(connection.execute("SELECT COUNT(*) FROM memory_items").fetchone()[0])
                if count >= MAX_MEMORY_ITEMS:
                    raise MemoryUnavailableError("Memory capacity reached; delete or export older records")
                key = self._keys.get_or_create(create=True)
                project_tag = self._project_tag(key, clean_project)
                memory_id = secrets.token_urlsafe(18)
                expires_at = now + settings["retention_days"] * 86400
                nonce = os.urandom(12)
                aad = self._aad(memory_id, project_tag, clean_type, now, expires_at)
                payload = json.dumps({"text": clean_text}, ensure_ascii=False).encode("utf-8")
                try:
                    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
                except ImportError as exc:
                    raise MemoryUnavailableError("The cryptography package is required for memory storage") from exc
                ciphertext = AESGCM(key).encrypt(nonce, payload, aad)
                with connection:
                    connection.execute(
                        "INSERT INTO memory_items(id, project_tag, memory_type, created_at, expires_at, nonce, ciphertext) "
                        "VALUES(?, ?, ?, ?, ?, ?, ?)",
                        (memory_id, project_tag, clean_type, now, expires_at, nonce, ciphertext),
                    )
                return {
                    "id": memory_id,
                    "memory_type": clean_type,
                    "created_at": now,
                    "expires_at": expires_at,
                    "text": clean_text,
                }
            except sqlite3.Error as exc:
                raise MemoryUnavailableError("Memory record could not be stored") from exc
            finally:
                connection.close()

    def list_items(self, project_id: Any) -> list[dict[str, Any]]:
        clean_project = self.validate_project_id(project_id)
        with self._lock:
            connection = self._connect(create=False)
            if connection is None:
                return []
            try:
                now = self._clock()
                settings = self._settings(connection)
                self._purge_expired(connection, now, settings["retention_days"])
                rows = connection.execute(
                    "SELECT id, project_tag, memory_type, created_at, expires_at, nonce, ciphertext "
                    "FROM memory_items ORDER BY created_at DESC LIMIT ?",
                    (MAX_MEMORY_ITEMS,),
                ).fetchall()
                with connection:
                    pass
                return self._decrypt_rows(rows, clean_project)
            except sqlite3.Error as exc:
                raise MemoryUnavailableError("Memory records could not be loaded") from exc
            finally:
                connection.close()

    def update(
        self,
        *,
        project_id: Any,
        memory_id: Any,
        text: Any,
        confirm: Any,
        sensitive_consent: Any,
    ) -> dict[str, Any]:
        if confirm is not True:
            raise MemoryConsentError("Explicit confirmation is required to edit a memory")
        clean_project = self.validate_project_id(project_id)
        clean_text, _ = self.validate_memory(text, "semantic")
        if self.needs_sensitive_consent(clean_text) and sensitive_consent is not True:
            raise MemoryConsentError("This memory appears sensitive; explicitly consent or remove sensitive details")
        if not isinstance(memory_id, str) or not memory_id or len(memory_id) > 128:
            raise ValueError("memory_id is invalid")
        with self._lock:
            connection = self._connect(create=False)
            if connection is None:
                raise KeyError("Memory record was not found")
            try:
                key = self._keys.get_or_create(create=False)
                project_tag = self._project_tag(key, clean_project)
                row = connection.execute(
                    "SELECT memory_type, created_at, expires_at FROM memory_items WHERE id=? AND project_tag=?",
                    (memory_id, project_tag),
                ).fetchone()
                if row is None:
                    raise KeyError("Memory record was not found in this project")
                memory_type, created_at, expires_at = row
                now = self._clock()
                if expires_at <= now:
                    connection.execute("DELETE FROM memory_items WHERE id=?", (memory_id,))
                    with connection:
                        pass
                    connection.execute("VACUUM")
                    raise KeyError("Memory record expired")
                nonce = os.urandom(12)
                aad = self._aad(memory_id, project_tag, memory_type, created_at, expires_at)
                payload = json.dumps({"text": clean_text}, ensure_ascii=False).encode("utf-8")
                from cryptography.hazmat.primitives.ciphers.aead import AESGCM
                ciphertext = AESGCM(key).encrypt(nonce, payload, aad)
                with connection:
                    connection.execute(
                        "UPDATE memory_items SET nonce=?, ciphertext=? WHERE id=? AND project_tag=?",
                        (nonce, ciphertext, memory_id, project_tag),
                    )
                connection.execute("VACUUM")
                return {
                    "id": memory_id,
                    "memory_type": memory_type,
                    "created_at": created_at,
                    "expires_at": expires_at,
                    "text": clean_text,
                }
            except sqlite3.Error as exc:
                raise MemoryUnavailableError("Memory record could not be updated") from exc
            finally:
                connection.close()

    def delete(self, *, project_id: Any, memory_id: Any, confirm: Any) -> None:
        if confirm is not True:
            raise MemoryConsentError("Explicit confirmation is required to delete a memory")
        clean_project = self.validate_project_id(project_id)
        if not isinstance(memory_id, str) or not memory_id or len(memory_id) > 128:
            raise ValueError("memory_id is invalid")
        with self._lock:
            connection = self._connect(create=False)
            if connection is None:
                raise KeyError("Memory record was not found")
            try:
                key = self._keys.get_or_create(create=False)
                project_tag = self._project_tag(key, clean_project)
                with connection:
                    cursor = connection.execute(
                        "DELETE FROM memory_items WHERE id=? AND project_tag=?",
                        (memory_id, project_tag),
                    )
                if cursor.rowcount != 1:
                    raise KeyError("Memory record was not found in this project")
                connection.execute("VACUUM")
            except sqlite3.Error as exc:
                raise MemoryUnavailableError("Memory record could not be securely deleted") from exc
            finally:
                connection.close()

    def search(self, query: str, project_id: Any, top_k: int = 4) -> list[dict[str, Any]]:
        settings = self.settings()
        if not settings["enabled"] or not query.strip():
            return []
        clean_project = self.validate_project_id(project_id)
        records = self.list_items(clean_project)
        ranked_input = [
            {"id": index, "label": item["memory_type"], "text": item["text"], "memory_id": item["id"]}
            for index, item in enumerate(records)
        ]
        ranked = score_notes(query, ranked_input, top_k=max(1, min(top_k, 12)))
        by_id = {item["id"]: item for item in records}
        return [by_id[item["memory_id"]] for item in ranked]

    def delete_all(self, *, confirm: Any) -> None:
        if confirm is not True:
            raise MemoryConsentError("Explicit confirmation is required to clear memory")
        with self._lock:
            if self._path.is_symlink():
                raise MemoryUnavailableError("Memory database must not be a symbolic link")
            database_exists = self._path.exists()
            if database_exists:
                connection = self._connect(create=False)
                if connection is not None:
                    try:
                        with connection:
                            connection.execute("DELETE FROM memory_items")
                            connection.execute("DELETE FROM memory_settings")
                        connection.execute("VACUUM")
                    except sqlite3.Error as exc:
                        raise MemoryUnavailableError("Memory database could not be cleared") from exc
                    finally:
                        connection.close()
            if database_exists:
                self._keys.delete()
            try:
                self._path.unlink(missing_ok=True)
            except OSError as exc:
                raise MemoryUnavailableError("Encrypted memory file could not be removed") from exc
