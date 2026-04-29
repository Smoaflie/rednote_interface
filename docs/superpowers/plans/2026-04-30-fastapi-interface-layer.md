# FastAPI Interface Layer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a maintainable FastAPI interface server that matches the OpenAPI contract and keeps each interface group in a separate module.

**Architecture:** Use a small FastAPI app factory, Pydantic request/response models, an in-memory session service, and route modules split by interface group. This first server is contract-faithful and runtime-ready, while platform/XHS transport integrations remain behind service boundaries.

**Tech Stack:** Python 3.11+, FastAPI, Pydantic v2, standard-library `unittest`, OpenAPI docs toolchain under `api-docs/`.

---

### Task 1: Contract Cleanup

**Files:**
- Modify: `api-docs/openapi/openapi.base.yaml`
- Modify: `api-docs/openapi/i18n/zh.yaml`
- Modify: `api-docs/openapi/i18n/en.yaml`
- Modify: `api-docs/openapi/examples/*.json`

- [ ] Move `DELETE /v1/sessions/{session_id}` to `DELETE /admin/v1/sessions/{session_id}`.
- [ ] Put `purpose` on `SessionCreated` and `SessionState`.
- [ ] Merge `search_ref_id` into each `SearchPost`, removing parallel `search_refs`.
- [ ] Merge comment handles into `Comment`, removing parallel `root_comment_handles`.
- [ ] Represent `LoginActionRequest` as a discriminated union in implementation and document action-specific required fields.
- [ ] Run `cd api-docs; npm run docs:check`.

### Task 2: Test First

**Files:**
- Create: `tests/test_api_contract.py`

- [ ] Write tests for session create/list/bind/unbind/admin destroy.
- [ ] Write tests for login action validation and multi-round QR status.
- [ ] Write tests for search/note/comment handle flow.
- [ ] Write tests for uniform error envelopes.
- [ ] Run `python -m unittest discover -s tests -p "test_*.py"` and verify failures are due to missing app implementation.

### Task 3: FastAPI Skeleton

**Files:**
- Create: `pyproject.toml`
- Create: `interface_layer/__init__.py`
- Create: `interface_layer/app.py`
- Create: `interface_layer/api/dependencies.py`
- Create: `interface_layer/api/routes/*.py`

- [ ] Add app factory and route registration.
- [ ] Split routes by `sessions`, `login`, `search`, `notes`, `comments`, `diagnostics`, `admin`.
- [ ] Keep route files thin; delegate behavior to services.

### Task 4: Models and Services

**Files:**
- Create: `interface_layer/models/common.py`
- Create: `interface_layer/models/requests.py`
- Create: `interface_layer/models/responses.py`
- Create: `interface_layer/services/errors.py`
- Create: `interface_layer/services/session_store.py`

- [ ] Add shared envelope, meta, and error models.
- [ ] Add action-specific login request models.
- [ ] Add in-memory session store with token binding and strict current-position handles.
- [ ] Add centralized error registry and FastAPI exception handler.

### Task 5: Verification

**Files:**
- Modify as needed based on failing tests.

- [ ] Run `python -m unittest discover -s tests -p "test_*.py"`.
- [ ] Run `cd api-docs; npm run docs:check`.
- [ ] Check `git status --short`.
- [ ] Commit with Conventional Commits when green.
