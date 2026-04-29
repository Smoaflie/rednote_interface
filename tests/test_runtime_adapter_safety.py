import os
import unittest
from unittest.mock import patch

from interface_layer.runtime.factory import build_runtime
from interface_layer.runtime.base import RuntimeBackendError
from interface_layer.runtime.xhs_runtime_adapter import XhsRuntimeAdapter, build_attach_settings, parse_cookie_header, require_cookie_keys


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
                "cdp_url": "http://127.0.0.1:9222",
            },
            "C:/isolated/sess_1",
        )

        self.assertEqual(settings["user_data_dir"], "C:/isolated/sess_1")
        self.assertEqual(settings["cdp_url"], "http://127.0.0.1:9222")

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


class FakeAccountPool:
    def __init__(self) -> None:
        self.cookies: list[str] = []

    async def upsert_account(self, **kwargs):
        self.cookies.append(kwargs["cookie"])
        return type("Account", (), {"account_id": "acc_cookie"})()


class FakeOriginalService:
    def __init__(self) -> None:
        self.create_calls: list[object] = []

    async def create_session(self, payload):
        self.create_calls.append(payload)
        if not getattr(payload, "account_id", ""):
            raise type(
                "RuntimeErrorLike",
                (Exception,),
                {"code": "invalid_state", "message": "no available account with cookie could be selected", "diagnostics": {}},
            )()
        return type("Record", (), {"session_id": "rt_cookie", "status": "initialized"})()

    async def get_login_state(self, session_id):
        return {"data": {"state": "ready", "required_action": "none", "runtime_session_id": session_id}}


class FakeSessionCreateInput:
    def __init__(self, **kwargs) -> None:
        self.__dict__.update(kwargs)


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

        login = await adapter.run_login_action(
            "pending:sess_1",
            {"action": "cookie", "cookie": "a1=aaa; web_session=bbb"},
        )

        self.assertEqual(login["state"], "ready")
        self.assertEqual(login["_runtime_session_id"], "rt_cookie")
        self.assertEqual(adapter._account_pool.cookies, ["a1=aaa; web_session=bbb"])
        self.assertEqual(adapter._service.create_calls[-1].account_id, "acc_cookie")


if __name__ == "__main__":
    unittest.main()
