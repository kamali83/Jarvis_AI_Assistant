from __future__ import annotations

import sqlite3
import importlib.util
import tempfile
import unittest
from pathlib import Path

from core.memory import (
    EncryptedMemoryStore,
    MemoryConsentError,
    MemoryUnavailableError,
)


class FakeKeyProvider:
    def __init__(self, available: bool = True) -> None:
        self.key = None
        self.is_available = available
        self.deleted = False

    def available(self) -> bool:
        return self.is_available

    def get_or_create(self, create: bool) -> bytes:
        if not self.is_available:
            raise MemoryUnavailableError("fake secure key store unavailable")
        if self.key is None:
            if not create:
                raise MemoryUnavailableError("fake key absent")
            self.key = bytes(range(32))
        return self.key

    def delete(self) -> None:
        self.key = None
        self.deleted = True


@unittest.skipUnless(importlib.util.find_spec("cryptography"), "install memory extras from requirements.txt")
class EncryptedMemoryTests(unittest.TestCase):
    def make_store(self, clock=None):
        temp = tempfile.TemporaryDirectory()
        provider = FakeKeyProvider()
        store = EncryptedMemoryStore(
            Path(temp.name) / "data" / "memory.sqlite3",
            provider,
            clock=clock,
        )
        self.addCleanup(temp.cleanup)
        return store, provider, Path(temp.name)

    def enable(self, store, *, cloud=False, retention=90):
        return store.set_settings(
            enabled=True,
            retention_days=retention,
            allow_cloud_context=cloud,
            consent=True,
            cloud_consent=cloud,
        )

    def test_memory_is_opt_in_and_encrypted_in_sqlite(self) -> None:
        store, _provider, root = self.make_store()
        self.assertFalse(store.status()["enabled"])
        self.enable(store)
        saved = store.save(
            project_id="jarvis-project",
            text="Use concise status summaries.",
            memory_type="preference",
            confirm=True,
            sensitive_consent=False,
        )

        database = root / "data" / "memory.sqlite3"
        self.assertEqual(store.list_items("jarvis-project")[0]["id"], saved["id"])
        self.assertEqual(database.stat().st_mode & 0o777, 0o600)
        self.assertEqual(database.parent.stat().st_mode & 0o777, 0o700)
        raw = database.read_bytes()
        self.assertNotIn(b"Use concise status summaries.", raw)

    def test_memory_is_project_scoped_and_search_is_local(self) -> None:
        store, _provider, _root = self.make_store()
        self.enable(store)
        store.save(
            project_id="jarvis",
            text="Prefer short release notes.",
            memory_type="preference",
            confirm=True,
            sensitive_consent=False,
        )
        store.save(
            project_id="finance-app",
            text="The accounting close is on the last Friday.",
            memory_type="project",
            confirm=True,
            sensitive_consent=False,
        )

        self.assertEqual(len(store.list_items("jarvis")), 1)
        self.assertEqual(len(store.list_items("finance-app")), 1)
        matches = store.search("release notes", "jarvis")
        self.assertEqual(matches[0]["text"], "Prefer short release notes.")

    def test_enable_and_sensitive_memory_require_explicit_consent(self) -> None:
        store, _provider, _root = self.make_store()
        with self.assertRaisesRegex(MemoryConsentError, "Explicit consent"):
            store.set_settings(
                enabled=True,
                retention_days=90,
                allow_cloud_context=False,
                consent=False,
                cloud_consent=False,
            )
        self.enable(store)

        with self.assertRaisesRegex(MemoryConsentError, "appears sensitive"):
            store.save(
                project_id="jarvis",
                text="My email is person@example.com",
                memory_type="semantic",
                confirm=True,
                sensitive_consent=False,
            )
        saved = store.save(
            project_id="jarvis",
            text="My email is person@example.com",
            memory_type="semantic",
            confirm=True,
            sensitive_consent=True,
        )
        self.assertEqual(saved["memory_type"], "semantic")

    def test_cloud_memory_sharing_requires_separate_consent(self) -> None:
        store, _provider, _root = self.make_store()
        with self.assertRaisesRegex(MemoryConsentError, "Separate consent"):
            store.set_settings(
                enabled=True,
                retention_days=90,
                allow_cloud_context=True,
                consent=True,
                cloud_consent=False,
            )

    def test_save_edit_delete_and_clear_all_controls(self) -> None:
        store, provider, root = self.make_store()
        self.enable(store)
        saved = store.save(
            project_id="jarvis",
            text="Old wording.",
            memory_type="lesson",
            confirm=True,
            sensitive_consent=False,
        )
        updated = store.update(
            project_id="jarvis",
            memory_id=saved["id"],
            text="Corrected wording.",
            confirm=True,
            sensitive_consent=False,
        )
        self.assertEqual(updated["text"], "Corrected wording.")
        store.delete(project_id="jarvis", memory_id=saved["id"], confirm=True)
        self.assertEqual(store.list_items("jarvis"), [])

        store.save(
            project_id="jarvis",
            text="Temporary memory.",
            memory_type="episode",
            confirm=True,
            sensitive_consent=False,
        )
        store.delete_all(confirm=True)
        self.assertTrue(provider.deleted)
        self.assertFalse((root / "data" / "memory.sqlite3").exists())
        self.assertFalse(store.status()["enabled"])

    def test_retention_removes_old_records_after_policy_is_shortened(self) -> None:
        now = [1000.0]
        store, _provider, _root = self.make_store(clock=lambda: now[0])
        self.enable(store, retention=30)
        saved = store.save(
            project_id="jarvis",
            text="Retain this test until cutoff.",
            memory_type="episode",
            confirm=True,
            sensitive_consent=False,
        )
        now[0] += 10 * 86400
        store.set_settings(
            enabled=True,
            retention_days=5,
            allow_cloud_context=False,
            consent=True,
            cloud_consent=False,
        )

        self.assertEqual(store.list_items("jarvis"), [])

    def test_disable_stops_retrieval_but_keeps_user_managed_records(self) -> None:
        store, _provider, _root = self.make_store()
        self.enable(store)
        saved = store.save(
            project_id="jarvis",
            text="Keep this but do not retrieve it while disabled.",
            memory_type="preference",
            confirm=True,
            sensitive_consent=False,
        )
        store.set_settings(
            enabled=False,
            retention_days=90,
            allow_cloud_context=False,
            consent=False,
            cloud_consent=False,
        )

        self.assertEqual(store.search("do not retrieve", "jarvis"), [])
        self.assertEqual(store.list_items("jarvis")[0]["id"], saved["id"])

    def test_tampered_ciphertext_fails_closed(self) -> None:
        store, _provider, root = self.make_store()
        self.enable(store)
        store.save(
            project_id="jarvis",
            text="Authenticated memory content.",
            memory_type="semantic",
            confirm=True,
            sensitive_consent=False,
        )
        database = root / "data" / "memory.sqlite3"
        connection = sqlite3.connect(database)
        try:
            connection.execute("UPDATE memory_items SET ciphertext=?", (b"tampered",))
            connection.commit()
        finally:
            connection.close()

        with self.assertRaisesRegex(MemoryUnavailableError, "failed authentication"):
            store.list_items("jarvis")

    def test_unavailable_key_store_fails_closed(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        store = EncryptedMemoryStore(Path(temp.name) / "memory.sqlite3", FakeKeyProvider(available=False))
        with self.assertRaisesRegex(MemoryUnavailableError, "keyring"):
            self.enable(store)


if __name__ == "__main__":
    unittest.main()
