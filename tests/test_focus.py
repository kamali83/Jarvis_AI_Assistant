from __future__ import annotations

import unittest

from core.focus import FocusConflictError, FocusSession, FocusSessionError


class FocusSessionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = 1000.0
        self.focus = FocusSession(clock=lambda: self.now)

    def test_start_pause_resume_and_completion(self) -> None:
        started = self.focus.start(1, "review roadmap")
        self.assertEqual(started["state"], "active")
        self.assertEqual(started["remaining_seconds"], 60)

        self.now += 15
        paused = self.focus.pause()
        self.assertEqual(paused["state"], "paused")
        self.assertEqual(paused["remaining_seconds"], 45)

        self.now += 300
        self.assertEqual(self.focus.status()["remaining_seconds"], 45)
        resumed = self.focus.resume()
        self.assertEqual(resumed["state"], "active")

        self.now += 45
        completed = self.focus.status()
        self.assertEqual(completed["state"], "completed")
        self.assertFalse(completed["active"])

    def test_active_session_rejects_second_start_and_can_be_aborted(self) -> None:
        self.focus.start(10)
        with self.assertRaises(FocusConflictError):
            self.focus.start(5)

        ended = self.focus.abort()
        self.assertEqual(ended["state"], "aborted")
        self.assertEqual(ended["remaining_seconds"], 0)

    def test_invalid_duration_and_topic_are_rejected(self) -> None:
        for duration in (0, 181, True, 1.5):
            with self.subTest(duration=duration):
                with self.assertRaises(FocusSessionError):
                    self.focus.start(duration)

        with self.assertRaisesRegex(FocusSessionError, "topic"):
            self.focus.start(1, "x" * 121)

    def test_invalid_transitions_are_rejected(self) -> None:
        with self.assertRaises(FocusSessionError):
            self.focus.pause()
        with self.assertRaises(FocusSessionError):
            self.focus.resume()
        with self.assertRaises(FocusSessionError):
            self.focus.abort()


if __name__ == "__main__":
    unittest.main()
