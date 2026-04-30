from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from interface_layer.runtime.session_state import RuntimeSessionState


def _id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(8)}"


class MockRuntime:
    async def create_session(self, payload: dict[str, Any]) -> "MockRuntimeSession":
        return MockRuntimeSession(payload)


class MockRuntimeSession:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._runtime_state = RuntimeSessionState()
        self._state: dict[str, Any] = {
            "qr_sequence": 0,
            "profile": payload.get("user_data_dir", ""),
        }

    def snapshot(self) -> dict[str, Any]:
        return self._runtime_state.snapshot()

    async def close(self) -> None:
        self._state.clear()

    async def run_login_action(self, payload: dict[str, Any]) -> dict[str, Any]:
        action = payload.get("action")
        if action == "cookie":
            return self._runtime_state.set_login({"state": "ready", "required_action": "none"})
        elif action == "qrcode":
            self._state["qr_sequence"] += 1
            return self._runtime_state.set_login(self._qr_challenge(self._state["qr_sequence"]))
        elif action == "phone_start":
            return self._runtime_state.set_login({"state": "waiting_sms", "required_action": "submit_sms_code"})
        elif action == "phone_submit":
            return self._runtime_state.set_login({"state": "ready", "required_action": "none"})
        return await self.get_login_status()

    async def get_login_status(self) -> dict[str, Any]:
        return dict(self._runtime_state.login)

    async def search_posts(self, payload: dict[str, Any]) -> dict[str, Any]:
        keyword = str(payload.get("keyword") or "")
        raw_item = {
            "note_id": "65f0example",
            "title": f"{keyword} 示例笔记",
            "xsec_token": "mock_xsec_token",
            "xsec_source": "pc_search",
            "author": {"nickname": "demo"},
        }
        result = {
            "keyword": keyword,
            "items": [
                {
                    "id": raw_item["note_id"],
                    "note_id": raw_item["note_id"],
                    "xsec_token": raw_item["xsec_token"],
                    "xsec_source": raw_item["xsec_source"],
                    "model_type": "note",
                    "raw": raw_item,
                }
            ],
            "cursor": "",
            "has_more": False,
            "raw": {"items": [raw_item], "cursor": "", "has_more": False},
        }
        return self._runtime_state.set_search_result(result, payload)

    async def open_note_from_search(self, search_ref_id: str) -> dict[str, Any]:
        search_item = self._runtime_state.search_item(search_ref_id)
        raw_item = search_item.get("raw") if isinstance(search_item.get("raw"), dict) else {}
        raw_note = {"note_id": search_item["note_id"], "title": raw_item.get("title", "")}
        result = {"source": "search_ref", "note": raw_note, "raw": raw_note}
        return self._runtime_state.set_note(result, search_item)

    async def open_note_by_xsec(self, payload: dict[str, Any]) -> dict[str, Any]:
        raw_note = {"note_id": payload["note_id"], "title": "xsec note"}
        result = {"source": "xsec", "note": raw_note, "raw": raw_note}
        return self._runtime_state.set_note(result, payload)

    async def fetch_root_comments(self, note_handle: str | None, cursor: str | None, limit: int) -> dict[str, Any]:
        note_context = self._runtime_state.note_context(note_handle)
        raw_comment = {"comment_id": "c_demo", "content": "demo", "user": {}}
        result = {
            "comments": [{**raw_comment, "raw": raw_comment}],
            "cursor": "",
            "has_more": False,
            "raw": {"comments": [raw_comment], "cursor": "", "has_more": False},
        }
        return self._runtime_state.set_root_comments(result, note_context)

    async def fetch_sub_comments(self, root_comment_handle: str, cursor: str | None, limit: int) -> dict[str, Any]:
        self._runtime_state.sub_comment_payload(root_comment_handle, cursor, limit)
        raw_comment = {"comment_id": "sc_demo", "content": "sub demo", "user": {}}
        result = {
            "comments": [{**raw_comment, "raw": raw_comment}],
            "cursor": "",
            "has_more": False,
            "raw": {"comments": [raw_comment], "cursor": "", "has_more": False},
        }
        return self._runtime_state.set_sub_comments(result, root_comment_handle)

    @staticmethod
    def _qr_challenge(sequence: int) -> dict[str, Any]:
        issued = datetime.now(UTC).replace(microsecond=0)
        expires = issued + timedelta(minutes=2)
        return {
            "state": "waiting_qr_scan",
            "required_action": "scan_qr",
            "challenge": {
                "challenge_id": _id("qrch"),
                "type": "login_qr" if sequence == 1 else "security_qr",
                "sequence": sequence,
                "status": "pending",
                "image_base64": "iVBORw0KGgoAAAANSUhEUgAA...",
                "image_mime": "image/png",
                "issued_at": issued.isoformat().replace("+00:00", "Z"),
                "expires_at": expires.isoformat().replace("+00:00", "Z"),
            },
        }
