import asyncio
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from interface_layer.services.errors import InterfaceError
from interface_layer.services.session_store import SessionStore
from tests.test_runtime_delegation import RecordingRuntime


class SessionPersistenceTests(unittest.TestCase):
    def test_created_session_is_loaded_from_filesystem(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = SessionStore(RecordingRuntime(), profile_root=root)
            session_id = store.create_session("persisted", {"backend_mode": "api"})["session_id"]

            session_file = root / session_id / "session.json"
            self.assertTrue(session_file.exists())
            self.assertEqual(json.loads(session_file.read_text(encoding="utf-8"))["purpose"], "persisted")

            restored = SessionStore(RecordingRuntime(), profile_root=root)
            items = restored.list_sessions()

            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]["session_id"], session_id)
            self.assertEqual(items[0]["purpose"], "persisted")
            self.assertEqual(items[0]["status"], "created")

    def test_bound_session_restores_as_idle_without_old_token(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = SessionStore(RecordingRuntime(), profile_root=root)
            session_id = store.create_session("bound-before-restart")["session_id"]
            token = asyncio.run(store.bind(session_id))["token"]

            restored = SessionStore(RecordingRuntime(), profile_root=root)
            state = restored.get(session_id)

            self.assertFalse(state.bound)
            self.assertIsNone(state.token)
            self.assertEqual(state.status, "idle")
            self.assertEqual(state.runtime_session_id, "")
            with self.assertRaises(InterfaceError) as raised:
                restored.require_token(session_id, token)
            self.assertEqual(raised.exception.code, "invalid_session_token")


if __name__ == "__main__":
    unittest.main()
