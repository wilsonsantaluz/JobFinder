"""Schemas Pydantic v2 para contratos REST da API JobFinder (/api/v1)."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class JobItem(BaseModel):
    id: int
    title: str
    company: str
    location: str
    city: str
    uf: str
    country: str
    remote: str
    family: str
    seniority: str
    tags: list[str]
    url: str
    posted_at: float | None = None
    first_seen: float
    last_seen: float
    is_new: bool
    seen: bool = False
    comments_count: int = 0


class JobListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[JobItem]


class CommentItem(BaseModel):
    id: int
    user_id: int
    nickname: str
    body: str
    created_at: float
    is_mine: bool = False


class VisitInfo(BaseModel):
    first_view: float
    last_view: float
    views: int
    clicked_at: float | None = None
    applied_at: float | None = None


class JobDetail(JobItem):
    status: str
    closed_at: float | None = None
    ats: str
    department: str
    description: str
    can_apply: bool
    visit: VisitInfo | None = None
    comments_enabled: bool = False
    comments: list[CommentItem] = Field(default_factory=list)


class CityFacet(BaseModel):
    key: str
    name: str
    count: int


class FacetsResponse(BaseModel):
    familia: dict[str, int]
    nivel: dict[str, int]
    modo: dict[str, int]
    pais: dict[str, int]
    uf: dict[str, int]
    cidades: list[CityFacet]
    total: int
    companies: int
    last_checked: float | None = None
    new_24h: int
    labels: dict[str, dict[str, str]]


class CompanyItem(BaseModel):
    company: str
    count: int
    latest: float | None = None


class UserInfo(BaseModel):
    id: int
    email: str
    nickname: str
    banned: bool = False
    is_owner: bool = False


class AuthStateResponse(BaseModel):
    accounts_enabled: bool
    user: UserInfo | None = None
    csrf_token: str = ""
    turnstile_sitekey: str = ""
    min_password: int
    max_password: int
    comment_min: int
    comment_max: int


class AuthResultResponse(BaseModel):
    user: UserInfo
    csrf_token: str
    recovery_code: str | None = None


class RegisterRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)
    nickname: str = Field(max_length=40)
    accepted_terms: bool = False
    turnstile_token: str = ""


class LoginRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


class RecoverRequest(BaseModel):
    email: str = Field(max_length=254)
    code: str = Field(max_length=80)
    password: str = Field(max_length=200)


class NicknameRequest(BaseModel):
    nickname: str = Field(max_length=40)


class DeleteAccountRequest(BaseModel):
    password: str = Field(max_length=200)


class AppliedRequest(BaseModel):
    applied: bool


class CommentCreateRequest(BaseModel):
    body: str = Field(max_length=1500)


class CommentReportRequest(BaseModel):
    reason: str = Field(default="", max_length=300)


class HistoryItem(BaseModel):
    posting_id: int
    title: str
    company: str
    location: str
    url: str
    first_view: float
    last_view: float
    views: int
    clicked_at: float | None = None
    applied_at: float | None = None
    status: str


class HistoryResponse(BaseModel):
    total: int
    page: int
    page_size: int
    counts: dict[str, int]
    items: list[HistoryItem]


class DashboardPageResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[dict[str, Any]]


class ProfileRequest(BaseModel):
    profile: dict


class ProfileResponse(BaseModel):
    profile: dict
    updated_at: float | None = None

