from __future__ import annotations

import json
import re
from typing import Any


def normalize_search_item(item: dict[str, Any]) -> dict[str, Any]:
    raw = _as_dict(item)
    normalized = _as_dict(_to_snake(raw))
    note_card = _as_dict(normalized.get("note_card"))
    note_id = str(normalized.get("id") or normalized.get("note_id") or note_card.get("note_id") or "").strip()
    xsec_token = str(normalized.get("xsec_token") or note_card.get("xsec_token") or "").strip()
    return {
        "id": note_id,
        "note_id": note_id,
        "xsec_token": xsec_token,
        "xsec_source": str(normalized.get("xsec_source") or "pc_search").strip(),
        "model_type": str(normalized.get("model_type") or "note"),
        "raw": raw,
    }


def normalize_note_detail(note: dict[str, Any] | None, *, note_id: str, xsec_source: str, xsec_token: str) -> dict[str, Any]:
    raw = _as_dict(_to_snake(note or {}))
    if isinstance(raw.get("note_card"), dict):
        raw = _as_dict(raw.get("note_card"))
    if isinstance(raw.get("note"), dict):
        raw = _as_dict(raw.get("note"))
    user = _as_dict(raw.get("user"))
    interact = _as_dict(raw.get("interact_info"))
    image_list = _as_list(raw.get("image_list")) or _image_list_from_images(raw.get("images"))
    normalized_id = str(raw.get("note_id") or raw.get("id") or note_id or "").strip()
    return {
        "note_id": normalized_id,
        "id": normalized_id,
        "xsec_token": str(raw.get("xsec_token") or xsec_token or "").strip(),
        "xsec_source": str(raw.get("xsec_source") or xsec_source or "pc_search").strip(),
        "type": raw.get("type") or "normal",
        "title": raw.get("title") or "",
        "desc": raw.get("desc") or raw.get("description") or "",
        "time": raw.get("time") or raw.get("create_time") or 0,
        "last_update_time": raw.get("last_update_time") or raw.get("update_time") or 0,
        "user": {
            "user_id": user.get("user_id") or user.get("id") or "",
            "nickname": user.get("nickname") or user.get("name") or "",
            "avatar": user.get("avatar") or user.get("image") or "",
        },
        "interact_info": {
            "liked_count": _to_int(interact.get("liked_count")),
            "collected_count": _to_int(interact.get("collected_count")),
            "comment_count": _to_int(interact.get("comment_count")),
            "share_count": _to_int(interact.get("share_count")),
        },
        "image_list": image_list,
        "tag_list": _as_list(raw.get("tag_list")),
        "video": _as_dict(raw.get("video")),
        "ip_location": raw.get("ip_location") or "",
    }


def normalize_comment_item(comment: dict[str, Any], *, note_id: str, fallback_parent_id: str = "") -> dict[str, Any]:
    raw_comment = _as_dict(comment)
    raw = _as_dict(_to_snake(raw_comment))
    comment_id = str(raw.get("id") or raw.get("comment_id") or "").strip()
    if not comment_id:
        return {}
    user_info = _as_dict(raw.get("user_info")) or _user_info_from_user(raw.get("user"))
    parent_id = str(raw.get("parent_comment_id") or _as_dict(raw.get("target_comment")).get("id") or fallback_parent_id or "").strip()
    target_comment = {"id": parent_id} if parent_id else _as_dict(raw.get("target_comment"))
    return {
        "id": comment_id,
        "comment_id": comment_id,
        "note_id": str(raw.get("note_id") or note_id or "").strip(),
        "content": raw.get("content") or raw.get("text") or "",
        "create_time": raw.get("create_time") or raw.get("time") or 0,
        "like_count": _to_int(raw.get("like_count") or raw.get("liked_count")),
        "ip_location": raw.get("ip_location") or "",
        "user_info": user_info,
        "target_comment": target_comment,
        "sub_comment_count": _to_int(raw.get("sub_comment_count")),
        "pictures": _as_list(raw.get("pictures")) or _image_list_from_images(raw.get("image_list")),
        "raw": raw_comment,
    }


def extract_note_detail_from_html(note_id: str, html: str) -> dict[str, Any] | None:
    match = re.search(r"window\.__INITIAL_STATE__=({.*})</script>", html)
    if match is None:
        return None
    payload = match.group(1).replace("undefined", '""')
    state = json.loads(payload)
    note_state = _as_dict(_get_any(state, "note"))
    detail_map = _as_dict(_get_any(note_state, "noteDetailMap", "note_detail_map"))
    detail = _as_dict(detail_map.get(note_id))
    note = _get_any(detail, "note")
    return _as_dict(note)


def classify_note_html(html: str) -> str:
    page = str(html or "").lower()
    if "notedetailmap" in page:
        return "normal"
    if any(signal in page for signal in ("web-login/captcha", "verifyuuid", "verifytype", "扫码验证", "请通过验证")):
        return "captcha"
    if any(signal in page for signal in ("请先登录", "登录后查看", "登录后查看更多", "web-login")):
        return "login_required"
    if any(signal in page for signal in ("页面不存在", "内容无法展示", "笔记不存在", "404")):
        return "not_found"
    if any(signal in page for signal in ("访问过于频繁", "异常请求", "error-page", "系统检测到异常")):
        return "risk"
    return "unknown"


def _to_snake(value: Any) -> Any:
    if isinstance(value, list):
        return [_to_snake(item) for item in value]
    if isinstance(value, dict):
        return {_camel_to_snake(str(key)): _to_snake(item) for key, item in value.items()}
    return value


def _camel_to_snake(value: str) -> str:
    value = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", value)
    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", value).lower()


def _as_dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _as_list(value: Any) -> list[Any]:
    return list(value) if isinstance(value, list) else []


def _get_any(value: Any, *keys: str) -> Any:
    if not isinstance(value, dict):
        return None
    for key in keys:
        if key in value:
            return value[key]
    return None


def _to_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _image_list_from_images(value: Any) -> list[dict[str, str]]:
    return [{"url_default": str(item.get("url_default") or item.get("url") or "")} for item in _as_list(value) if isinstance(item, dict)]


def _user_info_from_user(value: Any) -> dict[str, Any]:
    user = _as_dict(value)
    return {
        "user_id": user.get("user_id") or user.get("id") or "",
        "nickname": user.get("nickname") or user.get("name") or "",
        "image": user.get("image") or user.get("avatar") or "",
    }
