from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from typing import Any


def _id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(8)}"


class MockRuntime:
    async def create_session(self, payload: dict[str, Any]) -> "MockRuntimeSession":
        return MockRuntimeSession(payload)


class MockRuntimeSession:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._state: dict[str, Any] = {
            "login": {"state": "not_started", "required_action": "none"},
            "qr_sequence": 0,
            "profile": payload.get("user_data_dir", ""),
        }

    async def close(self) -> None:
        self._state.clear()

    async def run_login_action(self, payload: dict[str, Any]) -> dict[str, Any]:
        action = payload.get("action")
        if action == "cookie":
            self._state["login"] = {"state": "ready", "required_action": "none"}
        elif action == "qrcode":
            self._state["qr_sequence"] += 1
            self._state["login"] = self._qr_challenge(self._state["qr_sequence"])
        elif action == "phone_start":
            self._state["login"] = {"state": "waiting_sms", "required_action": "submit_sms_code"}
        elif action == "phone_submit":
            self._state["login"] = {"state": "ready", "required_action": "none"}
        return dict(self._state["login"])

    async def get_login_status(self) -> dict[str, Any]:
        return dict(self._state["login"])

    async def search_posts(self, payload: dict[str, Any]) -> dict[str, Any]:
        keyword = str(payload.get("keyword") or "")
        return {
            "keyword": keyword,
            "items": [
                {
                    "result_index": 0,
                    "note_id": "65f0example",
                    "title": f"{keyword} 示例笔记",
                    "xsec_token": "mock_xsec_token",
                    "xsec_source": "pc_search",
                    "author": {"nickname": "demo"},
                }
            ],
            "cursor": "",
            "has_more": False,
        }

    async def open_note_from_search(self, search_item: dict[str, Any]) -> dict[str, Any]:
        return {"source": "search_ref", "note": {"note_id": search_item["note_id"], "title": search_item.get("title", "")}}

    async def open_note_by_xsec(self, payload: dict[str, Any]) -> dict[str, Any]:
        return {"source": "xsec", "note": {"note_id": payload["note_id"], "title": "xsec note"}}

    async def fetch_root_comments(self, payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "comments": [{"comment_id": "c_demo", "content": "demo", "user": {}}],
            "cursor": "",
            "has_more": False,
        }

    async def fetch_sub_comments(self, payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "comments": [{"comment_id": "sc_demo", "content": "sub demo", "user": {}}],
            "cursor": "",
            "has_more": False,
        }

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
