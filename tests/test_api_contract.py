import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from interface_layer.app import create_app
from interface_layer.runtime.mock import MockRuntime


class InterfaceApiContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = TemporaryDirectory()
        self.client = TestClient(create_app(runtime=MockRuntime(), profile_root=Path(self.temp_dir.name)))

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _create_bound_session(self) -> tuple[str, str]:
        created = self.client.post("/v1/sessions", json={"purpose": "contract-test"})
        self.assertEqual(created.status_code, 201)
        session_id = created.json()["data"]["session_id"]
        bound = self.client.post(f"/v1/sessions/{session_id}/bind")
        self.assertEqual(bound.status_code, 200)
        token = bound.json()["data"]["token"]
        return session_id, token

    def test_session_lifecycle_uses_public_list_and_admin_destroy(self) -> None:
        empty = self.client.get("/v1/sessions")
        self.assertEqual(empty.status_code, 200)
        self.assertEqual(empty.json()["data"]["items"], [])

        created = self.client.post("/v1/sessions", json={"purpose": "research"})
        self.assertEqual(created.status_code, 201)
        created_body = created.json()
        session_id = created_body["data"]["session_id"]
        self.assertEqual(created_body["data"]["purpose"], "research")
        self.assertNotIn("session_id", created_body["meta"])

        listed = self.client.get("/v1/sessions")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.json()["data"]["items"][0]["purpose"], "research")

        bound = self.client.post(f"/v1/sessions/{session_id}/bind")
        self.assertEqual(bound.status_code, 200)
        token = bound.json()["data"]["token"]

        busy = self.client.post(f"/v1/sessions/{session_id}/bind")
        self.assertEqual(busy.status_code, 409)
        self.assertEqual(busy.json()["error"]["code"], "session_busy")

        wrong_unbind = self.client.post(
            f"/v1/sessions/{session_id}/unbind",
            json={"token": "wrong"},
        )
        self.assertEqual(wrong_unbind.status_code, 401)
        self.assertEqual(wrong_unbind.json()["error"]["code"], "invalid_session_token")

        unbound = self.client.post(
            f"/v1/sessions/{session_id}/unbind",
            json={"token": token},
        )
        self.assertEqual(unbound.status_code, 200)

        public_destroy = self.client.delete(f"/v1/sessions/{session_id}")
        self.assertEqual(public_destroy.status_code, 404)

        unauthorized = self.client.delete(f"/admin/v1/sessions/{session_id}")
        self.assertEqual(unauthorized.status_code, 401)

        destroyed = self.client.delete(
            f"/admin/v1/sessions/{session_id}",
            headers={"X-Admin-Token": "dev-admin-token"},
        )
        self.assertEqual(destroyed.status_code, 200)

    def test_login_qrcode_can_return_multiple_challenges(self) -> None:
        session_id, token = self._create_bound_session()

        first = self.client.post(
            f"/v1/sessions/{session_id}/login",
            json={"token": token, "action": "qrcode"},
        )
        self.assertEqual(first.status_code, 200)
        first_data = first.json()["data"]
        self.assertEqual(first_data["required_action"], "scan_qr")
        self.assertEqual(first_data["challenge"]["sequence"], 1)
        self.assertEqual(first_data["challenge"]["type"], "login_qr")

        second = self.client.post(
            f"/v1/sessions/{session_id}/login",
            json={"token": token, "action": "qrcode"},
        )
        self.assertEqual(second.status_code, 200)
        second_challenge = second.json()["data"]["challenge"]
        self.assertEqual(second_challenge["sequence"], 2)
        self.assertEqual(second_challenge["type"], "security_qr")

        status = self.client.get(
            f"/v1/sessions/{session_id}/login/status",
            params={"token": token},
        )
        self.assertEqual(status.status_code, 200)
        self.assertEqual(
            status.json()["data"]["challenge"]["challenge_id"],
            second_challenge["challenge_id"],
        )

        missing_cookie = self.client.post(
            f"/v1/sessions/{session_id}/login",
            json={"token": token, "action": "cookie"},
        )
        self.assertEqual(missing_cookie.status_code, 400)
        self.assertEqual(missing_cookie.json()["error"]["code"], "login_required_input")

    def test_search_note_and_comment_handles_are_embedded_in_items(self) -> None:
        session_id, token = self._create_bound_session()
        logged_in = self.client.post(
            f"/v1/sessions/{session_id}/login",
            json={"token": token, "action": "cookie", "cookie": "a1=x; web_session=y"},
        )
        self.assertEqual(logged_in.status_code, 200)

        search = self.client.post(
            f"/v1/sessions/{session_id}/search/posts",
            json={"token": token, "keyword": "露营装备"},
        )
        self.assertEqual(search.status_code, 200)
        search_data = search.json()["data"]
        self.assertNotIn("search_refs", search_data)
        search_item = search_data["items"][0]
        self.assertIn("search_ref_id", search_item)

        opened = self.client.post(
            f"/v1/sessions/{session_id}/notes/open-from-search",
            json={"token": token, "search_ref_id": search_item["search_ref_id"]},
        )
        self.assertEqual(opened.status_code, 200)
        note_handle = opened.json()["data"]["note_handle"]

        comments = self.client.post(
            f"/v1/sessions/{session_id}/comments/root",
            json={"token": token, "note_handle": note_handle},
        )
        self.assertEqual(comments.status_code, 200)
        comment_data = comments.json()["data"]
        self.assertNotIn("root_comment_handles", comment_data)
        root_comment = comment_data["comments"][0]
        self.assertIn("root_comment_handle", root_comment)

        sub = self.client.post(
            f"/v1/sessions/{session_id}/comments/sub",
            json={"token": token, "root_comment_handle": root_comment["root_comment_handle"]},
        )
        self.assertEqual(sub.status_code, 200)

        stale = self.client.post(
            f"/v1/sessions/{session_id}/comments/sub",
            json={"token": token, "root_comment_handle": "rch_stale"},
        )
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.json()["error"]["code"], "invalid_context")


if __name__ == "__main__":
    unittest.main()
