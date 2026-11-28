"""Privacy-minimal, explicit user ratings for completed JARVIS answers."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import stat
import threading
import uuid


class FeedbackError(ValueError):
    """Raised when a feedback token or rating is invalid or unavailable."""


class FeedbackExpiredError(FeedbackError):
    """Raised when feedback refers to an expired or already-used answer token."""


class FeedbackUnavailableError(FeedbackError):
    """Raised when feedback storage or bounded in-memory capacity is unavailable."""


class FeedbackStore:
    MAX_PENDING = 4096
    MAX_LOG_BYTES = 2 * 1024 * 1024
    TOKEN_TTL = timedelta(hours=1)
    _TOKEN_RE = re.compile(r"^[a-f0-9]{32}$")
    _MODEL_RE = re.compile(r"^[A-Za-z0-9._:/+-]{1,128}$")

    def __init__(self, path: Path) -> None:
        self._path = path
        self._pending: dict[str, tuple[datetime, dict[str, object]]] = {}
        self._lock = threading.Lock()

    def issue(self, model: str, mode: str, source_count: int) -> str:
        if not isinstance(model, str) or not self._MODEL_RE.fullmatch(model):
            model = "unknown"
        if not isinstance(mode, str) or mode not in {"legacy", "parallel_agents", "abstained"}:
            raise FeedbackError("Invalid feedback context")
        if isinstance(source_count, bool) or not isinstance(source_count, int) or not 0 <= source_count <= 6:
            raise FeedbackError("Invalid source count")

        now = datetime.now(timezone.utc)
        with self._lock:
            self._expire(now)
            if len(self._pending) >= self.MAX_PENDING:
                raise FeedbackUnavailableError("Feedback is temporarily unavailable")
            token = uuid.uuid4().hex
            self._pending[token] = (now, {
                "model": model,
                "mode": mode,
                "source_count": source_count,
            })
        return token

    def record(self, token: str, rating: str) -> None:
        if not isinstance(token, str) or not self._TOKEN_RE.fullmatch(token):
            raise FeedbackError("Invalid or expired feedback token")
        if not isinstance(rating, str) or rating not in {"helpful", "not_helpful"}:
            raise FeedbackError("Rating must be helpful or not_helpful")

        now = datetime.now(timezone.utc)
        with self._lock:
            self._expire(now)
            context = self._pending.get(token)
            if context is None:
                raise FeedbackExpiredError("Invalid or expired feedback token")
            _, metadata = context
            record = {
                "feedback_id": token,
                "created_at": now.isoformat(timespec="seconds"),
                **metadata,
                "rating": rating,
            }
            encoded = (json.dumps(record, separators=(",", ":"), sort_keys=True) + "\n").encode("utf-8")
            self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            flags = os.O_APPEND | os.O_CREAT | os.O_WRONLY
            if hasattr(os, "O_NOFOLLOW"):
                flags |= os.O_NOFOLLOW
            descriptor = os.open(self._path, flags, 0o600)
            try:
                file_stat = os.fstat(descriptor)
                if not stat.S_ISREG(file_stat.st_mode):
                    raise FeedbackUnavailableError("Feedback log is not a regular file")
                if file_stat.st_size + len(encoded) > self.MAX_LOG_BYTES:
                    raise FeedbackUnavailableError("Feedback log limit reached")
                os.fchmod(descriptor, 0o600)
                written = os.write(descriptor, encoded)
                if written != len(encoded):
                    raise OSError("Incomplete feedback write")
            finally:
                os.close(descriptor)
            del self._pending[token]

    def _expire(self, now: datetime) -> None:
        expired = [
            token for token, (issued_at, _) in self._pending.items()
            if now - issued_at > self.TOKEN_TTL
        ]
        for token in expired:
            del self._pending[token]
