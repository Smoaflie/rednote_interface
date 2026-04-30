import asyncio
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from fastapi.testclient import TestClient

from interface_layer.app import create_app
from interface_layer.runtime.base import RuntimeBackendError
from interface_layer.services.errors import InterfaceError
from interface_layer.services.session_store import SessionStore


class RecordingRuntime:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.fail_next: RuntimeBackendError | None = None

    async def create_session(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(("create_session", payload))
        return {"runtime_session_id": f"rt_{payload['session_id']}", "status": "home"}

    async def close_session(self, runtime_session_id: str) -> None:
        self.calls.append(("close_session", {"runtime_session_id": runtime_session_id}))

    async def run_login_action(self, runtime_session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(("run_login_action", {"runtime_session_id": runtime_session_id, **payload}))
        return {"state": "ready", "required_action": "none"}

    async def get_login_status(self, runtime_session_id: str) -> dict[str, Any]:
        self.calls.append(("get_login_status", {"runtime_session_id": runtime_session_id}))
        return {"state": "ready", "required_action": "none"}

    async def search_posts(self, runtime_session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(("search_posts", {"runtime_session_id": runtime_session_id, **payload}))
        if self.fail_next is not None:
            error = self.fail_next
            self.fail_next = None
            raise error
        return {
            "keyword": payload["keyword"],
            "items": [
                {
                    "note_id": "note_1",
                    "title": "帐篷选购",
                    "xsec_token": "tok_1",
                    "xsec_source": "pc_search",
                    "author": {"nickname": "alice"},
                }
            ],
            "cursor": "cursor_1",
            "has_more": False,
        }

    async def open_note_from_search(self, runtime_session_id: str, search_item: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(("open_note_from_search", {"runtime_session_id": runtime_session_id, "search_item": search_item}))
        return {"source": "search_ref", "note": {"note_id": search_item["note_id"], "title": search_item["title"]}}

    async def open_note_by_xsec(self, runtime_session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(("open_note_by_xsec", {"runtime_session_id": runtime_session_id, **payload}))
        return {"source": "xsec", "note": {"note_id": payload["note_id"], "title": "direct"}}

    async def fetch_root_comments(self, runtime_session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(("fetch_root_comments", {"runtime_session_id": runtime_session_id, **payload}))
        return {"comments": [{"comment_id": "root_1", "content": "不错", "user": {}}], "cursor": "", "has_more": False}

    async def fetch_sub_comments(self, runtime_session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(("fetch_sub_comments", {"runtime_session_id": runtime_session_id, **payload}))
        return {"subComments": [{"comment_id": "sub_1", "content": "同意", "user": {}}], "cursor": "", "has_more": False}


class RuntimeDelegationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = TemporaryDirectory()
        self.runtime = RecordingRuntime()
        self.client = TestClient(create_app(runtime=self.runtime, profile_root=Path(self.temp_dir.name)))

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _bound_session(self) -> tuple[str, str]:
        created = self.client.post("/v1/sessions", json={"purpose": "runtime-test"})
        self.assertEqual(created.status_code, 201)
        session_id = created.json()["data"]["session_id"]
        bound = self.client.post(f"/v1/sessions/{session_id}/bind")
        self.assertEqual(bound.status_code, 200)
        return session_id, bound.json()["data"]["token"]

    def test_bound_session_creates_profile_and_delegates_linear_flow(self) -> None:
        session_id, token = self._bound_session()
        create_call = self.runtime.calls[0]
        self.assertEqual(create_call[0], "create_session")
        self.assertEqual(create_call[1]["session_id"], session_id)
        self.assertTrue(Path(create_call[1]["user_data_dir"]).is_dir())

        login = self.client.post(
            f"/v1/sessions/{session_id}/login",
            json={"token": token, "action": "cookie", "cookie": "a1=x; web_session=y"},
        )
        self.assertEqual(login.status_code, 200)
        self.assertEqual(login.json()["data"]["state"], "ready")

        search = self.client.post(
            f"/v1/sessions/{session_id}/search/posts",
            json={"token": token, "keyword": "帐篷", "sort": "time_descending", "filters": {"time": "week"}, "page": 2, "page_size": 10},
        )
        self.assertEqual(search.status_code, 200)
        search_item = search.json()["data"]["items"][0]
        self.assertIn("search_ref_id", search_item)
        self.assertNotIn("search_refs", search.json()["data"])
        search_call = [item for item in self.runtime.calls if item[0] == "search_posts"][0][1]
        self.assertEqual(search_call["keyword"], "帐篷")
        self.assertEqual(search_call["sort"], "time_descending")
        self.assertEqual(search_call["filters"], {"time": "week"})

        opened = self.client.post(
            f"/v1/sessions/{session_id}/notes/open-from-search",
            json={"token": token, "search_ref_id": search_item["search_ref_id"]},
        )
        self.assertEqual(opened.status_code, 200)
        note_handle = opened.json()["data"]["note_handle"]
        open_call = [item for item in self.runtime.calls if item[0] == "open_note_from_search"][0][1]
        self.assertEqual(open_call["search_item"]["note_id"], "note_1")

        comments = self.client.post(
            f"/v1/sessions/{session_id}/comments/root",
            json={"token": token, "note_handle": note_handle, "limit": 5},
        )
        self.assertEqual(comments.status_code, 200)
        root_comment = comments.json()["data"]["comments"][0]
        self.assertIn("root_comment_handle", root_comment)

        sub = self.client.post(
            f"/v1/sessions/{session_id}/comments/sub",
            json={"token": token, "root_comment_handle": root_comment["root_comment_handle"], "limit": 3},
        )
        self.assertEqual(sub.status_code, 200)
        self.assertIn("comments", sub.json()["data"])
        sub_call = [item for item in self.runtime.calls if item[0] == "fetch_sub_comments"][0][1]
        self.assertEqual(sub_call["root_comment_id"], "root_1")

    def test_runtime_error_maps_to_interface_error_envelope(self) -> None:
        session_id, token = self._bound_session()
        self.client.post(
            f"/v1/sessions/{session_id}/login",
            json={"token": token, "action": "cookie", "cookie": "a1=x; web_session=y"},
        )
        self.runtime.fail_next = RuntimeBackendError("risk_blocked", "ip risk", {"reason": "300012"})

        response = self.client.post(
            f"/v1/sessions/{session_id}/search/posts",
            json={"token": token, "keyword": "帐篷"},
        )

        self.assertEqual(response.status_code, 429)
        body = response.json()
        self.assertFalse(body["ok"])
        self.assertEqual(body["error"]["code"], "risk_blocked")
        self.assertEqual(body["error"]["details"], {"runtime_code": "risk_blocked", "reason": "300012"})

    def test_search_returns_risk_blocked_when_login_state_is_risk_blocked(self) -> None:
        session_id, token = self._bound_session()
        record = self.client.app.state.session_store.get(session_id)
        record.login = {"state": "risk_blocked", "risk_triggered": True, "error": "300012"}

        response = self.client.post(
            f"/v1/sessions/{session_id}/search/posts",
            json={"token": token, "keyword": "帐篷"},
        )

        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.json()["error"]["code"], "risk_blocked")

    def test_rebind_reuses_existing_runtime_session(self) -> None:
        session_id, token = self._bound_session()
        first_runtime_id = self.runtime.calls[0][1]["session_id"]

        unbound = self.client.post(f"/v1/sessions/{session_id}/unbind", json={"token": token})
        self.assertEqual(unbound.status_code, 200)
        rebound = self.client.post(f"/v1/sessions/{session_id}/bind")
        self.assertEqual(rebound.status_code, 200)

        create_calls = [item for item in self.runtime.calls if item[0] == "create_session"]
        self.assertEqual(len(create_calls), 1)
        self.assertEqual(create_calls[0][1]["session_id"], first_runtime_id)

    def test_old_search_ref_is_rejected_after_new_position(self) -> None:
        session_id, token = self._bound_session()
        self.client.post(
            f"/v1/sessions/{session_id}/login",
            json={"token": token, "action": "cookie", "cookie": "a1=x; web_session=y"},
        )
        first = self.client.post(
            f"/v1/sessions/{session_id}/search/posts",
            json={"token": token, "keyword": "帐篷"},
        ).json()["data"]["items"][0]

        self.client.post(
            f"/v1/sessions/{session_id}/search/posts",
            json={"token": token, "keyword": "睡袋"},
        )
        stale = self.client.post(
            f"/v1/sessions/{session_id}/notes/open-from-search",
            json={"token": token, "search_ref_id": first["search_ref_id"]},
        )

        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.json()["error"]["code"], "stale_context")


class SlowRuntime(RecordingRuntime):
    async def create_session(self, payload: dict[str, Any]) -> dict[str, Any]:
        await asyncio.sleep(0.01)
        return await super().create_session(payload)


class SwitchingRuntime(RecordingRuntime):
    async def create_session(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(("create_session", payload))
        return {"runtime_session_id": "pending:sess_1", "status": "waiting_cookie"}

    async def run_login_action(self, runtime_session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(("run_login_action", {"runtime_session_id": runtime_session_id, **payload}))
        return {"state": "ready", "required_action": "none", "_runtime_session_id": "rt_cookie"}


class SessionStoreConcurrencyTests(unittest.IsolatedAsyncioTestCase):
    async def test_concurrent_bind_allows_single_owner(self) -> None:
        with TemporaryDirectory() as temp_dir:
            runtime = SlowRuntime()
            store = SessionStore(runtime, profile_root=Path(temp_dir))
            session_id = store.create_session("concurrency")["session_id"]

            results = await asyncio.gather(
                store.bind(session_id),
                store.bind(session_id),
                return_exceptions=True,
            )

            successes = [item for item in results if isinstance(item, dict)]
            failures = [item for item in results if isinstance(item, InterfaceError)]
            create_calls = [item for item in runtime.calls if item[0] == "create_session"]
            self.assertEqual(len(successes), 1)
            self.assertEqual(len(failures), 1)
            self.assertEqual(failures[0].code, "session_busy")
            self.assertEqual(len(create_calls), 1)

    async def test_login_can_replace_pending_runtime_session_id(self) -> None:
        with TemporaryDirectory() as temp_dir:
            runtime = SwitchingRuntime()
            store = SessionStore(runtime, profile_root=Path(temp_dir))
            session_id = store.create_session("cookie-login")["session_id"]
            token = (await store.bind(session_id))["token"]

            await store.run_login_action(
                session_id,
                type("Request", (), {"token": token, "model_dump": lambda _self, **_kwargs: {"token": token, "action": "cookie", "cookie": "a1=x; web_session=y"}})(),
            )
            await store.search_posts(
                session_id,
                token,
                type("Search", (), {"model_dump": lambda _self, **_kwargs: {"keyword": "帐篷", "filters": {}, "page": 1, "page_size": 10, "limit": 10}})(),
            )

            search_call = [item for item in runtime.calls if item[0] == "search_posts"][0][1]
            self.assertEqual(search_call["runtime_session_id"], "rt_cookie")


if __name__ == "__main__":
    unittest.main()
