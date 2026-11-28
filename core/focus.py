"""Thread-safe, in-memory focus timer state machine."""

from __future__ import annotations

import math
import time
from threading import Lock
from typing import Callable

MIN_FOCUS_MINUTES = 1
MAX_FOCUS_MINUTES = 180
MAX_TOPIC_LENGTH = 120


class FocusSessionError(ValueError):
    """A requested focus transition is invalid for the current state."""


class FocusConflictError(FocusSessionError):
    """A focus session is already active or paused."""


class FocusSession:
    """Manage one local focus timer; the timer is intentionally not persisted."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = Lock()
        self._state = "idle"
        self._deadline: float | None = None
        self._paused_remaining = 0.0
        self._duration_minutes = 0
        self._topic = ""

    def _refresh_locked(self, now: float) -> None:
        if self._state == "active" and self._deadline is not None and now >= self._deadline:
            self._state = "completed"
            self._deadline = None
            self._paused_remaining = 0.0

    def _status_locked(self, now: float) -> dict[str, object]:
        self._refresh_locked(now)
        if self._state == "active" and self._deadline is not None:
            remaining = max(0, math.ceil(self._deadline - now))
        elif self._state == "paused":
            remaining = max(0, math.ceil(self._paused_remaining))
        else:
            remaining = 0
        return {
            "state": self._state,
            "active": self._state in {"active", "paused"},
            "paused": self._state == "paused",
            "duration_minutes": self._duration_minutes,
            "remaining_seconds": remaining,
            "topic": self._topic,
        }

    def status(self) -> dict[str, object]:
        with self._lock:
            return self._status_locked(self._clock())

    def start(self, duration_minutes: int, topic: str = "") -> dict[str, object]:
        if isinstance(duration_minutes, bool) or not isinstance(duration_minutes, int):
            raise FocusSessionError("duration_minutes must be an integer")
        if not MIN_FOCUS_MINUTES <= duration_minutes <= MAX_FOCUS_MINUTES:
            raise FocusSessionError(
                f"duration_minutes must be between {MIN_FOCUS_MINUTES} and {MAX_FOCUS_MINUTES}"
            )
        if not isinstance(topic, str):
            raise FocusSessionError("topic must be text")
        clean_topic = " ".join(topic.split())
        if len(clean_topic) > MAX_TOPIC_LENGTH:
            raise FocusSessionError(f"topic must be at most {MAX_TOPIC_LENGTH} characters")

        with self._lock:
            now = self._clock()
            self._refresh_locked(now)
            if self._state in {"active", "paused"}:
                raise FocusConflictError("A focus session is already active")
            self._state = "active"
            self._duration_minutes = duration_minutes
            self._deadline = now + duration_minutes * 60
            self._paused_remaining = 0.0
            self._topic = clean_topic
            return self._status_locked(now)

    def pause(self) -> dict[str, object]:
        with self._lock:
            now = self._clock()
            self._refresh_locked(now)
            if self._state != "active" or self._deadline is None:
                raise FocusSessionError("There is no active focus session to pause")
            self._paused_remaining = max(0.0, self._deadline - now)
            self._deadline = None
            self._state = "paused"
            return self._status_locked(now)

    def resume(self) -> dict[str, object]:
        with self._lock:
            now = self._clock()
            self._refresh_locked(now)
            if self._state != "paused":
                raise FocusSessionError("There is no paused focus session to resume")
            self._deadline = now + self._paused_remaining
            self._paused_remaining = 0.0
            self._state = "active"
            return self._status_locked(now)

    def abort(self) -> dict[str, object]:
        with self._lock:
            now = self._clock()
            self._refresh_locked(now)
            if self._state not in {"active", "paused"}:
                raise FocusSessionError("There is no active focus session to end")
            self._state = "aborted"
            self._deadline = None
            self._paused_remaining = 0.0
            return self._status_locked(now)
