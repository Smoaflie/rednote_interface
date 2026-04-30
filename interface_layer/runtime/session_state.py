from __future__ import annotations

import secrets
from typing import Any

from interface_layer.runtime.base import RuntimeBackendError


def _id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(8)}"


def default_login() -> dict[str, Any]:
    return {"state": "not_started", "required_action": "none"}


def _note_id(payload: dict[str, Any]) -> str:
    return str(payload.get("note_id") or payload.get("id") or "")


def _note_token(payload: dict[str, Any]) -> str:
    return str(payload.get("xsec_token") or payload.get("note_token") or "")


def _search_signature(payload: dict[str, Any]) -> tuple[Any, ...]:
    filters = payload.get("filters") if isinstance(payload.get("filters"), dict) else {}
    return (
        str(payload.get("keyword") or ""),
        str(payload.get("sort") or "general"),
        tuple(sorted((str(key), str(value)) for key, value in filters.items())),
        int(payload.get("page_size") or 20),
        int(payload.get("limit") or 20),
    )


class RuntimeSessionState:
    def __init__(self) -> None:
        self.login: dict[str, Any] = default_login()
        self.current_context: dict[str, Any] = {}
        self.search_signature: tuple[Any, ...] | None = None
        self.search_refs: dict[str, dict[str, Any]] = {}
        self.root_comment_handles: dict[str, dict[str, Any]] = {}

    def snapshot(self) -> dict[str, Any]:
        return {
            "login": dict(self.login),
            "current_context": dict(self.current_context),
        }

    def set_login(self, login: dict[str, Any]) -> dict[str, Any]:
        self.login = dict(login)
        return dict(self.login)

    def set_search_result(self, result: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
        signature = _search_signature(payload)
        if self.search_signature != signature:
            self.search_refs = {}
            self.search_signature = signature
        offset = len(self.search_refs)
        items = [self._remember_search_item(item, offset + index) for index, item in enumerate(result.get("items", []))]
        self.current_context = {"type": "search", "keyword": payload["keyword"], "page": payload.get("page", 1)}
        return {**result, "items": items}

    def search_item(self, search_ref_id: str) -> dict[str, Any]:
        item = self.search_refs.get(search_ref_id)
        if item is None:
            raise RuntimeBackendError("stale_context", "search reference is stale")
        return item

    def set_note(self, result: dict[str, Any], source_payload: dict[str, Any]) -> dict[str, Any]:
        note = dict(result.get("note") or {})
        note_id = _note_id(note) or _note_id(source_payload)
        note_token = _note_token(note) or _note_token(source_payload)
        note_handle = _id("noteh")
        self.current_context = {
            "type": "note",
            "note_handle": note_handle,
            "note_id": note_id,
            "note_token": note_token,
        }
        self.root_comment_handles.clear()
        return {"note_handle": note_handle, **result}

    def note_context(self, note_handle: str | None = None) -> dict[str, Any]:
        current = self.current_context
        if current.get("type") != "note":
            raise RuntimeBackendError("invalid_context", "current context is not note")
        if note_handle is not None and note_handle != current.get("note_handle"):
            raise RuntimeBackendError("invalid_context", "note handle does not match current context")
        return {
            "note_handle": str(current.get("note_handle") or ""),
            "note_id": str(current.get("note_id") or ""),
            "note_token": str(current.get("note_token") or ""),
        }

    def set_root_comments(self, result: dict[str, Any], note_context: dict[str, Any]) -> dict[str, Any]:
        comments = [self._remember_root_comment(item) for item in result.get("comments", [])]
        return {**result, "note_handle": note_context["note_handle"], "comments": comments}

    def sub_comment_payload(self, root_comment_handle: str, cursor: str | None, limit: int) -> dict[str, Any]:
        root_comment = self.root_comment_handles.get(root_comment_handle)
        if root_comment is None:
            raise RuntimeBackendError("invalid_context", "root comment handle does not match current context")
        return {
            **self.note_context(),
            "root_comment_id": root_comment["root_comment_id"],
            "cursor": cursor or "",
            "limit": limit,
        }

    @staticmethod
    def set_sub_comments(result: dict[str, Any], root_comment_handle: str) -> dict[str, Any]:
        normalized = dict(result)
        if "comments" not in normalized and "subComments" in normalized:
            normalized["comments"] = normalized["subComments"]
        return {**normalized, "root_comment_handle": root_comment_handle}

    def _remember_search_item(self, item: dict[str, Any], index: int) -> dict[str, Any]:
        search_ref_id = _id("sref")
        normalized = {**item, "result_index": item.get("result_index", index), "search_ref_id": search_ref_id}
        self.search_refs[search_ref_id] = normalized
        return normalized

    def _remember_root_comment(self, item: dict[str, Any]) -> dict[str, Any]:
        root_comment_id = str(item.get("comment_id") or item.get("id") or "")
        handle = _id("rch")
        self.root_comment_handles[handle] = {"root_comment_id": root_comment_id, "comment": item}
        return {**item, "root_comment_handle": handle}
