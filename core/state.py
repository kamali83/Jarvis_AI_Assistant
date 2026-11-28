"""Per-session server-side conversation history."""

from __future__ import annotations

from collections import OrderedDict, deque
from threading import Lock

MAX_SESSION_ID_LENGTH = 128


class SessionStore:
    """Thread-safe bounded conversation history with least-recently-used eviction."""

    def __init__(self, max_messages: int = 12, max_sessions: int = 128) -> None:
        if max_messages < 1:
            raise ValueError("max_messages must be positive")
        if max_sessions < 1:
            raise ValueError("max_sessions must be positive")
        self._max_messages = max_messages
        self._max_sessions = max_sessions
        self._sessions: OrderedDict[str, deque[dict[str, str]]] = OrderedDict()
        self._lock = Lock()

    @staticmethod
    def validate_session_id(session_id: str) -> None:
        if not isinstance(session_id, str) or not session_id:
            raise ValueError("session_id must not be empty")
        if len(session_id) > MAX_SESSION_ID_LENGTH:
            raise ValueError(f"session_id must be at most {MAX_SESSION_ID_LENGTH} characters")

    def get_history(self, session_id: str) -> list[dict[str, str]]:
        self.validate_session_id(session_id)
        with self._lock:
            dq = self._sessions.get(session_id)
            if dq is not None:
                self._sessions.move_to_end(session_id)
            return list(dq) if dq else []

    def append_turn(self, session_id: str, user_text: str, assistant_text: str) -> None:
        self.validate_session_id(session_id)
        with self._lock:
            dq = self._sessions.get(session_id)
            if dq is None:
                if len(self._sessions) >= self._max_sessions:
                    self._sessions.popitem(last=False)
                dq = deque(maxlen=self._max_messages)
                self._sessions[session_id] = dq
            else:
                self._sessions.move_to_end(session_id)
            dq.append({"role": "user", "content": user_text})
            dq.append({"role": "assistant", "content": assistant_text})

    def clear_all(self) -> None:
        with self._lock:
            self._sessions.clear()
