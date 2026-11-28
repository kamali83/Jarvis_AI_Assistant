from __future__ import annotations

import unittest

from core.state import MAX_SESSION_ID_LENGTH, SessionStore


class SessionStoreTests(unittest.TestCase):
    def test_evicts_least_recently_used_session(self) -> None:
        store = SessionStore(max_sessions=2)
        store.append_turn("first", "one", "reply one")
        store.append_turn("second", "two", "reply two")

        store.get_history("first")
        store.append_turn("third", "three", "reply three")

        self.assertEqual(store.get_history("first")[0]["content"], "one")
        self.assertEqual(store.get_history("second"), [])
        self.assertEqual(store.get_history("third")[0]["content"], "three")

    def test_rejects_session_ids_over_limit(self) -> None:
        store = SessionStore()

        with self.assertRaisesRegex(ValueError, "at most"):
            store.get_history("s" * (MAX_SESSION_ID_LENGTH + 1))

    def test_rejects_empty_session_ids(self) -> None:
        store = SessionStore()

        with self.assertRaisesRegex(ValueError, "must not be empty"):
            store.append_turn("", "question", "answer")


if __name__ == "__main__":
    unittest.main()
