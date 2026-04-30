from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field


BackendMode = Literal["api", "dom"]
SearchSort = Literal["general", "time_descending", "popularity_descending", "comment_descending", "collect_descending"]
XsecSource = Literal["pc_search", "pc_feed", "pc_user"]


class CreateSessionRequest(BaseModel):
    purpose: str | None = Field(default=None, max_length=256)
    backend_mode: BackendMode | None = None
    account_id: str | None = None
    debug_bypass: bool | None = None
    attach_settings: dict[str, str] = Field(default_factory=dict)


class BindSessionRequest(BaseModel):
    backend_mode: BackendMode | None = None
    account_id: str | None = None
    debug_bypass: bool | None = None
    attach_settings: dict[str, str] = Field(default_factory=dict)


class TokenRequest(BaseModel):
    token: str


class QrcodeLoginActionRequest(BaseModel):
    token: str
    action: Literal["qrcode"]


class CookieLoginActionRequest(BaseModel):
    token: str
    action: Literal["cookie"]
    cookie: str


class PhoneStartLoginActionRequest(BaseModel):
    token: str
    action: Literal["phone_start"]
    phone: str


class PhoneSubmitLoginActionRequest(BaseModel):
    token: str
    action: Literal["phone_submit"]
    code: str


LoginActionRequest = Annotated[
    QrcodeLoginActionRequest
    | CookieLoginActionRequest
    | PhoneStartLoginActionRequest
    | PhoneSubmitLoginActionRequest,
    Field(discriminator="action"),
]


class SearchPostsRequest(BaseModel):
    token: str
    keyword: str
    sort: SearchSort = "general"
    filters: dict[str, str] = Field(default_factory=dict)
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=50)
    limit: int = Field(default=20, ge=1, le=100)


class OpenNoteFromSearchRequest(BaseModel):
    token: str
    search_ref_id: str


class OpenNoteByXsecRequest(BaseModel):
    token: str
    note_id: str
    xsec_token: str
    xsec_source: XsecSource = "pc_search"


class FetchRootCommentsRequest(BaseModel):
    token: str
    note_handle: str | None = None
    cursor: str | None = None
    limit: int = Field(default=20, ge=1, le=50)


class FetchSubCommentsRequest(BaseModel):
    token: str
    root_comment_handle: str
    cursor: str | None = None
    limit: int = Field(default=10, ge=1, le=50)
