from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


SearchSort = Literal["general", "time_descending", "popularity_descending", "comment_descending", "collect_descending"]
SearchNoteTypeFilter = Literal["不限", "视频笔记", "普通笔记"]
SearchNoteTimeFilter = Literal["不限", "一天内", "一周内", "半年内"]
SearchNoteRangeFilter = Literal["不限", "已看过", "未看过", "已关注"]
SearchPosDistanceFilter = Literal["不限", "同城", "附近"]


class CreateSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purpose: str | None = Field(default=None, max_length=256)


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


class SearchFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filter_note_type: SearchNoteTypeFilter = Field(default="不限", description="笔记类型")
    filter_note_time: SearchNoteTimeFilter = Field(default="不限", description="发布时间")
    filter_note_range: SearchNoteRangeFilter = Field(default="不限", description="搜索范围")
    filter_pos_distance: SearchPosDistanceFilter = Field(default="不限", description="位置距离")
    geo: str | None = Field(default=None, description="Base64-encoded location payload for 同城 or 附近 filters.")


class SearchPostsRequest(BaseModel):
    token: str
    keyword: str
    sort: SearchSort = "general"
    filters: SearchFilters = Field(default_factory=SearchFilters)
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=50)
    limit: int = Field(default=20, ge=1, le=100)


class OpenNoteFromSearchRequest(BaseModel):
    token: str
    note_id: str


class OpenNoteByXsecRequest(BaseModel):
    token: str
    note_id: str
    xsec_token: str


class FetchRootCommentsRequest(BaseModel):
    token: str
    note_id: str
    cursor: str | None = None
    limit: int = Field(default=20, ge=1, le=50)


class FetchSubCommentsRequest(BaseModel):
    token: str
    root_comment_id: str
    cursor: str | None = None
    limit: int = Field(default=10, ge=1, le=50)
