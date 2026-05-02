from __future__ import annotations

from typing import Any

from interface_layer.services.errors import InterfaceError


def success(operation: str, data: dict[str, Any] | None = None, *, session_id: str | None = None) -> dict[str, Any]:
    payload = dict(data or {})
    guidance = _success_guidance(operation, payload)
    if guidance is not None:
        payload["guidance"] = guidance
    return {"ok": True, "data": payload}


def failure(operation: str, error: InterfaceError, *, session_id: str | None = None) -> dict[str, Any]:
    spec = error.spec
    error_payload: dict[str, Any] = {
        "ok": False,
        "error": {
            "code": error.code,
            "message": error.message or spec.message,
            "retryable": spec.retryable,
            "action": spec.action,
            "details": error.details,
        },
    }
    guidance = _failure_guidance(operation, error)
    if guidance is not None:
        error_payload["error"]["guidance"] = guidance
    return error_payload


def _success_guidance(operation: str, data: dict[str, Any]) -> dict[str, Any] | None:
    if operation == "xhs_login_get_status":
        state = str(_get_value(data, "state", "") or "")
        if state == "ready":
            return {
                "evidence_level": "login_ready",
                "can_support_claims": False,
                "next_action_type": "tool",
                "next_action": "xhs_search_posts",
            }
        required_action = str(_get_value(data, "required_action", "none") or "none")
        strategy = required_action if required_action != "none" else "login_required"
        return {
            "evidence_level": "none",
            "can_support_claims": False,
            "next_action_type": "strategy",
            "next_action": "none",
            "strategy": strategy,
            "recovery_hint": "当前登录态还没就绪，不要继续搜索；先按 required_action 处理后再重试 xhs_login_get_status。",
        }
    if operation == "xhs_search_posts":
        return {
            "evidence_level": "candidate_only",
            "can_support_claims": False,
            "next_action_type": "tool",
            "next_action": "xhs_note_open_from_search",
        }
    if operation in {"xhs_note_open_from_search", "xhs_note_open_by_xsec"}:
        return {
            "evidence_level": "note_opened",
            "can_support_claims": True,
            "next_action_type": "tool",
            "next_action": "xhs_comment_fetch_root",
        }
    if operation == "xhs_comment_fetch_root":
        payload = _result_payload(data)
        comments = _comments_from_result(payload)
        root_count = len(comments)
        has_more = bool(_get_value(payload, "has_more", False))
        has_embedded_sub_comments = any(_has_embedded_sub_comments(comment) for comment in comments)
        roots_with_more_sub_comments = sum(1 for comment in comments if bool(_get_value(comment, "sub_comment_has_more", False)))
        next_action = "xhs_comment_fetch_sub" if roots_with_more_sub_comments > 0 else ("xhs_comment_fetch_root" if has_more else "none")
        return {
            "evidence_level": "root_comments",
            "coverage": {
                "root_count": root_count,
                "has_more": has_more,
                "has_embedded_sub_comments": has_embedded_sub_comments,
                "roots_with_more_sub_comments": roots_with_more_sub_comments,
            },
            "next_action_type": "tool" if next_action != "none" else "none",
            "next_action": next_action,
        }
    if operation == "xhs_comment_fetch_sub":
        payload = _result_payload(data)
        comments = _comments_from_result(payload)
        has_more = bool(_get_value(payload, "has_more", False))
        return {
            "evidence_level": "sub_comments",
            "coverage": {
                "sub_count": len(comments),
                "has_more": has_more,
                "limit_cap": 5,
            },
            "next_action_type": "tool" if has_more else "none",
            "next_action": "xhs_comment_fetch_sub" if has_more else "none",
        }
    return None


def _failure_guidance(operation: str, error: InterfaceError) -> dict[str, Any] | None:
    if error.code == "backend_unavailable":
        return _backend_unavailable_guidance()
    if error.code == "stale_context":
        return {
            "next_action_type": "tool",
            "next_action": "xhs_search_posts",
            "recovery_hint": "重新搜索，并且只使用新搜索结果里的 note_id。",
        }
    if error.code == "invalid_context":
        return {
            "next_action_type": "tool",
            "next_action": "xhs_note_open_from_search",
            "candidate_tools": [
                "xhs_note_open_from_search",
                "xhs_note_open_by_xsec",
                "xhs_comment_fetch_root",
            ],
            "recovery_hint": "子评论场景需要先重新打开帖子，再重新拉根评论，之后用新的 root_comment_id 继续。",
        }
    if error.code == "parser_changed":
        return {
            "next_action_type": "strategy",
            "next_action": "none",
            "strategy": "choose_another_note",
            "parser_health": "raw_untrusted",
            "can_support_claims": False,
            "candidate_tools": ["xhs_diagnostics_get"],
            "recovery_hint": "raw_untrusted 不能支撑结论；请尝试切换到其他笔记，或先检查诊断再判断是否是解析器问题。",
        }
    if error.code == "invalid_request":
        limit_cap = _limit_cap_hint(operation, error.details)
        if limit_cap is not None:
            return {
                "next_action_type": "strategy",
                "next_action": "none",
                "strategy": "inspect_error",
                "limit_cap": limit_cap,
                "recovery_hint": "请求参数不合法；如果是 limit 问题，请按上限重试。",
            }
    return None


def _backend_unavailable_guidance() -> dict[str, Any]:
    return {
        "evidence_level": "none",
        "can_support_claims": False,
        "business_actions_allowed": False,
        "business_actions_disallowed_reason": "backend_unavailable",
        "tool_policy": "candidate_tools are business/data tools; allowed_next_tools are recovery tools before login readiness",
        "candidate_tools": [],
        "blocked_actions": [
            "xhs_search_posts",
            "xhs_note_open_from_search",
            "xhs_note_open_by_xsec",
            "xhs_comment_fetch_root",
            "xhs_comment_fetch_sub",
        ],
        "next_action_type": "strategy",
        "next_action": "none",
        "strategy": "retry_or_restart_backend",
        "allowed_next_tools": [
            "xhs_login_get_status",
            "xhs_diagnostics_get",
            "xhs_session_unbind",
        ],
        "recovery_hint": "不要继续搜索、打开帖子或获取评论。只允许重试登录状态、查诊断或解绑；不要切换到搜索、打开或评论。当前是浏览器/runtime 后端不可用，不是搜索/帖子证据，也不等同 login_required；先等待后重试 xhs_login_get_status，若持续失败由管理员重启服务或检查浏览器 CDP。",
    }


def _limit_cap_hint(operation: str, details: dict[str, Any]) -> int | None:
    if not _mentions_limit(details):
        return None
    if operation == "xhs_comment_fetch_sub":
        return 5
    if operation == "xhs_comment_fetch_root":
        return 10
    if operation == "xhs_search_posts":
        return 20
    return None


def _mentions_limit(value: Any) -> bool:
    if isinstance(value, dict):
        return any(key == "limit" or _mentions_limit(item) for key, item in value.items())
    if isinstance(value, (list, tuple, set)):
        return any(_mentions_limit(item) for item in value)
    if isinstance(value, str):
        return "limit" in value.lower()
    return False


def _comments_from_result(data: dict[str, Any]) -> list[dict[str, Any]]:
    comments = _get_value(data, "comments", [])
    if isinstance(comments, list):
        return [item for item in comments if isinstance(item, dict)]
    return []


def _result_payload(data: dict[str, Any]) -> dict[str, Any]:
    payload = _get_value(data, "data")
    if isinstance(payload, dict):
        nested = _get_value(payload, "data")
        if isinstance(nested, dict) and "raw" in payload:
            return nested
        return payload
    return data


def _has_embedded_sub_comments(comment: dict[str, Any]) -> bool:
    sub_comments = _get_value(comment, "sub_comments", [])
    return isinstance(sub_comments, list) and len(sub_comments) > 0


def _get_value(value: Any, key: str, default: Any = None) -> Any:
    if isinstance(value, dict):
        return value.get(key, default)
    return getattr(value, key, default)
