import os
import unittest
from unittest.mock import patch

from interface_layer.runtime.factory import build_runtime
from interface_layer.runtime.base import RuntimeBackendError
from interface_layer.runtime.xhs_runtime_adapter import (
    XhsRuntimeAdapter,
    build_attach_settings,
    parse_cookie_header,
    require_cookie_keys,
    websocket_cdp_url,
)


class RuntimeAdapterSafetyTests(unittest.TestCase):
    def test_runtime_factory_defaults_to_original_adapter(self) -> None:
        previous = os.environ.pop("XHS_INTERFACE_RUNTIME", None)
        try:
            with patch("interface_layer.runtime.xhs_runtime_adapter.XhsRuntimeAdapter") as adapter:
                build_runtime()
            adapter.assert_called_once()
        finally:
            if previous is not None:
                os.environ["XHS_INTERFACE_RUNTIME"] = previous

    def test_session_profile_overrides_caller_attach_settings(self) -> None:
        settings = build_attach_settings(
            {
                "user_data_dir": "C:/unsafe/shared-profile",
                "cdp_url": "ws://127.0.0.1:9222/devtools/browser/abc",
            },
            "C:/isolated/sess_1",
        )

        self.assertEqual(settings["user_data_dir"], "C:/isolated/sess_1")
        self.assertEqual(settings["cdp_url"], "ws://127.0.0.1:9222/devtools/browser/abc")

    def test_cookie_parser_requires_a1_and_web_session(self) -> None:
        cookie = parse_cookie_header("a1=aaa; web_session=bbb; extra=value")
        require_cookie_keys(cookie)

        self.assertEqual(cookie["a1"], "aaa")
        self.assertEqual(cookie["web_session"], "bbb")

    def test_missing_cookie_key_reports_login_required_input(self) -> None:
        with self.assertRaises(RuntimeBackendError) as raised:
            require_cookie_keys(parse_cookie_header("a1=aaa"))
        self.assertEqual(raised.exception.code, "missing_params")
        self.assertEqual(raised.exception.details["missing"], ["web_session"])

    def test_login_state_is_normalized_for_risk_and_ready(self) -> None:
        self.assertEqual(
            XhsRuntimeAdapter._normalize_login_state({"ok": True, "logged_in": True})["state"],
            "ready",
        )
        risk = XhsRuntimeAdapter._normalize_login_state({"ok": False, "risk_triggered": True, "error": "300012"})
        self.assertEqual(risk["state"], "risk_blocked")
        self.assertEqual(risk["required_action"], "inspect_diagnostics")


class FakeAccountPool:
    def __init__(self) -> None:
        self.cookies: list[str] = []

    async def upsert_account(self, **kwargs):
        self.cookies.append(kwargs["cookie"])
        return type("Account", (), {"account_id": "acc_cookie"})()


class FakeOriginalService:
    def __init__(self) -> None:
        self.create_calls: list[object] = []
        self.closed: list[str] = []
        self.sessions = []

    async def create_session(self, payload):
        self.create_calls.append(payload)
        return type("Record", (), {"session_id": "rt_cookie", "status": "initialized"})()

    async def get_login_state(self, session_id):
        return {"data": {"state": "ready", "required_action": "none", "runtime_session_id": session_id}}

    async def list_sessions(self):
        return self.sessions

    async def close_session(self, session_id):
        self.closed.append(session_id)


class FakeSessionCreateInput:
    def __init__(self, **kwargs) -> None:
        self.__dict__.update(kwargs)


class FakeNoteCommentsInput:
    def __init__(self, note_id="", note_token="", cursor="", limit=20) -> None:
        self.note_id = note_id
        self.note_token = note_token
        self.cursor = cursor
        self.limit = limit


class XhsRuntimeAdapterDeferredLoginTests(unittest.IsolatedAsyncioTestCase):
    async def test_bind_defers_until_cookie_login_initializes_runtime(self) -> None:
        adapter = XhsRuntimeAdapter.__new__(XhsRuntimeAdapter)
        adapter._service = FakeOriginalService()
        adapter._account_pool = FakeAccountPool()
        adapter._imports = {}
        adapter._pending_sessions = {}
        adapter._import = lambda _module, _name: FakeSessionCreateInput

        bound = await adapter.create_session({"session_id": "sess_1", "user_data_dir": "C:/profile/sess_1"})
        self.assertEqual(bound["runtime_session_id"], "pending:sess_1")
        self.assertEqual(bound["status"], "waiting_cookie")
        self.assertEqual(adapter._service.create_calls, [])

        login = await adapter.run_login_action(
            "pending:sess_1",
            {"action": "cookie", "cookie": "a1=aaa; web_session=bbb"},
        )

        self.assertEqual(login["state"], "ready")
        self.assertEqual(login["_runtime_session_id"], "rt_cookie")
        self.assertEqual(adapter._account_pool.cookies, ["a1=aaa; web_session=bbb"])
        self.assertEqual(adapter._service.create_calls[-1].account_id, "acc_cookie")
        self.assertEqual(adapter._service.create_calls[-1].attach_settings["cookie"], "a1=aaa; web_session=bbb")

    async def test_explicit_account_id_creates_runtime_during_bind(self) -> None:
        adapter = XhsRuntimeAdapter.__new__(XhsRuntimeAdapter)
        adapter._service = FakeOriginalService()
        adapter._account_pool = FakeAccountPool()
        adapter._imports = {}
        adapter._pending_sessions = {}
        adapter._import = lambda _module, _name: FakeSessionCreateInput

        bound = await adapter.create_session({"session_id": "sess_1", "user_data_dir": "C:/profile/sess_1", "account_id": "acc_existing"})

        self.assertEqual(bound["runtime_session_id"], "rt_cookie")
        self.assertEqual(adapter._service.create_calls[-1].account_id, "acc_existing")

    async def test_cookie_login_closes_existing_session_for_same_account(self) -> None:
        adapter = XhsRuntimeAdapter.__new__(XhsRuntimeAdapter)
        service = FakeOriginalService()
        service.sessions = [type("Record", (), {"session_id": "rt_old", "account_id": "acc_cookie", "status": "login_required"})()]
        adapter._service = service
        adapter._account_pool = FakeAccountPool()
        adapter._imports = {}
        adapter._pending_sessions = {"pending:sess_1": {"session_id": "sess_1", "user_data_dir": "C:/profile/sess_1"}}
        adapter._import = lambda _module, _name: FakeSessionCreateInput

        await adapter.run_login_action("pending:sess_1", {"action": "cookie", "cookie": "a1=aaa; web_session=bbb"})

        self.assertEqual(service.closed, ["rt_old"])

    async def test_root_comment_payload_strips_interface_handle_fields(self) -> None:
        adapter = XhsRuntimeAdapter.__new__(XhsRuntimeAdapter)
        service = FakeOriginalService()
        adapter._service = service
        adapter._account_pool = FakeAccountPool()
        adapter._imports = {}
        adapter._pending_sessions = {}
        adapter._import = lambda _module, _name: FakeNoteCommentsInput

        async def get_note_comments(_runtime_session_id, payload):
            service.comment_payload = payload
            return {"comments": []}

        service.get_note_comments = get_note_comments

        await adapter.fetch_root_comments(
            "rt_cookie",
            {
                "note_id": "note_1",
                "note_token": "tok_1",
                "note_handle": "noteh_1",
                "cursor": "",
                "limit": 5,
            },
        )

        self.assertEqual(service.comment_payload.note_id, "note_1")
        self.assertEqual(service.comment_payload.note_token, "tok_1")
        self.assertEqual(service.comment_payload.limit, 5)

    def test_http_cdp_url_is_converted_to_browser_websocket_url(self) -> None:
        body = b'{"webSocketDebuggerUrl":"ws://127.0.0.1:9222/devtools/browser/abc"}'

        class Response:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return body

        with patch("interface_layer.runtime.xhs_runtime_adapter.urlopen", return_value=Response()):
            self.assertEqual(
                websocket_cdp_url("http://127.0.0.1:9222"),
                "ws://127.0.0.1:9222/devtools/browser/abc",
            )

    def test_missing_cdp_url_is_discovered_as_websocket_before_runtime_create(self) -> None:
        adapter = XhsRuntimeAdapter.__new__(XhsRuntimeAdapter)
        adapter._imports = {}
        adapter._import = lambda _module, _name: FakeSessionCreateInput

        with (
            patch("interface_layer.runtime.xhs_runtime_adapter.discover_cdp_candidates", return_value=["http://127.0.0.1:9222"]),
            patch("interface_layer.runtime.xhs_runtime_adapter.websocket_cdp_url", return_value="ws://127.0.0.1:9222/devtools/browser/abc"),
        ):
            payload = adapter._build_create_input({"session_id": "sess_1", "user_data_dir": "C:/profile/sess_1", "account_id": "acc"})

        self.assertEqual(payload.attach_settings["cdp_url"], "ws://127.0.0.1:9222/devtools/browser/abc")


if __name__ == "__main__":
    unittest.main()
