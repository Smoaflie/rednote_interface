# XHS Interface Layer API Guide

This guide explains the contract behind `openapi/openapi.base.yaml`. The OpenAPI
file is the source of truth for endpoint shapes. This guide is the source of
truth for workflow rules that are awkward to express in OpenAPI alone.

## Goals

- Provide an API-only XHS capability service.
- Keep the interface layer generic enough for MCP clients, app backends,
  scheduled jobs, and future adapters.
- Expose atomic tools instead of high-level business workflows.
- Keep DOM operations out of the first official interface surface.

## Session Model

A session is a long-lived isolated XHS identity container.

Each session owns exactly one browser profile directory. Different sessions
never share a profile directory. Reusing the browser profile means reusing the
same `session_id`.

The interface layer generates every `session_id` and creates the profile from
service defaults. Runtime handles are in-memory execution objects owned by the
session. Login state, search references, the current note context, and comment
handles live in the runtime and reset after process restart; the runtime is
recreated from `session.json` and the profile. Callers store and reuse the
`session_id`; they do not choose stable names or paths.

## Binding Model

`session_id` is a resource identifier, not proof of ownership.

Normal applications can list sessions for discovery, occupancy checks, and
workflow coordination:

```text
GET /v1/sessions
```

The list endpoint does not return `user_data_dir`, tokens, cookies, raw
diagnostics, or other sensitive runtime data.

Before a caller can mutate or crawl through a session, it must bind the session:

```text
create_session -> session_id
bind_session(session_id) -> token
operation(session_id, token, ...)
unbind_session(session_id, token)
```

Rules:

- A session can have at most one active token.
- The token has no TTL.
- The session remains occupied until the holder unbinds it or an admin force
  unbinds it.
- Public operations that mutate session state or crawl data require
  `session_id + token`.
- Pure status queries may accept an optional token for logging and traceability.

## Login

The HTTP surface uses one login endpoint:

```text
POST /v1/sessions/{session_id}/login
```

The request `action` selects the concrete behavior:

- `cookie`: import cookie into the session profile.
- `qrcode`: start or continue QR-code login and return the current challenge.
- `phone_start`: start phone login by sending a verification code.
- `phone_submit`: submit a phone verification code.

Status is queried separately:

```text
GET /v1/sessions/{session_id}/login/status
```

This is a pure query. Token is optional.

QR-code login can require multiple sequential challenges. For example, after the
initial login QR is scanned successfully, the platform may still require a
secondary security QR scan. Applications should always use the latest
`challenge.challenge_id` and `challenge.sequence` returned by `login/status`;
when either changes, refresh the displayed QR code.

Typical states:

- `waiting_qr_scan` + `required_action=scan_qr`: display the current QR code.
- `waiting_qr_confirm` + `required_action=confirm_qr`: scanned, waiting for
  phone-side confirmation.
- new `challenge.type=security_qr` with an increased `sequence`: display the
  second QR code.
- `ready` + `required_action=none`: login is complete.

## Strict Current-Position Mode

The interface layer enforces the current session context.

Search creates search references. Opening a note from a search reference or xsec
parameters switches the current note context. Comment operations can only run
against the current note context.

Switching to a new note invalidates handles from the previous note.

This prevents mistakes such as opening note B and then accidentally fetching
comments for note A with stale handles.

## Handles

The interface layer returns internal handles:

- `search_ref_id`
- `note_handle`
- `root_comment_handle`

Handles are not platform tokens. They are short-lived references scoped to the
current session context. The service uses them to validate that an operation is
consistent with the current position.

Search references are embedded directly in search result items, and root comment
handles are embedded directly in comment items. The API does not return parallel
handle arrays that callers must align by index.

## Note Access

The note surface follows real platform access paths:

- `open-from-search`: open a note from a current search reference.
- `open-by-xsec`: construct the explorer URL from `note_id`, `xsec_token`, and
  `xsec_source`.

Both operations update the current note context and return note detail data.

## Diagnostics

Every response includes shared lightweight `meta`. `request_id`, `operation`,
`retry_count`, and `warnings` are always returned. Optional fields such as
`session_id` and `diagnostics_ref` are returned only when they apply; the service
does not return `null` placeholders.

- `request_id`
- `session_id`
- `operation`
- `retry_count`
- `warnings`
- `diagnostics_ref`

Heavy diagnostics are queried separately:

```text
GET /v1/sessions/{session_id}/diagnostics
```

## Error Model

Error responses use one shared shape:

```json
{
  "ok": false,
  "error": {
    "code": "invalid_context",
    "message": "root_comment_handle does not belong to the current note context",
    "retryable": false,
    "action": "reopen_note",
    "details": {}
  },
  "meta": {}
}
```

`code` is the stable business error code and should be the primary field for
application branching. `message` is for humans and is not a stable programmatic
contract. `retryable` means the exact same request can be retried without
changing parameters or session context. `action` is the suggested next
application-layer step, such as `fix_request`, `login`, `reopen_note`,
`wait_and_retry`, or `contact_admin`.

Each endpoint response section lists possible HTTP statuses, error codes,
possible causes, and suggested actions.

## Retry Rules

The interface layer may retry transient failures internally:

- network timeout
- connection reset
- HTTP 5xx

It must not retry these automatically:

- risk control
- login required
- invalid binding token
- invalid or stale context
- invalid xsec token
- parser/schema mismatch

Those errors should be returned to the caller with stable `code`, `retryable`,
and `action` fields.

## Public vs Admin Surface

Normal applications call `/v1/...`.

Only destructive management operations such as force-unbind and session destroy
live under `/admin/v1/...` and should be protected by deployment-level
authentication or a separate gateway policy. Normal applications must not call
admin endpoints directly.
