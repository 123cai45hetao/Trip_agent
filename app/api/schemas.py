"""FastAPI 请求 / 响应模型。"""
from __future__ import annotations

from pydantic import BaseModel, Field


class MessageIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    client_msg_id: str = Field(min_length=1, max_length=64)


class JobAccepted(BaseModel):
    job_id: str
    thread_id: str
    status: str


class JobError(BaseModel):
    code: str
    message: str


class JobView(BaseModel):
    job_id: str
    thread_id: str
    status: str
    stage: str | None = None
    error: JobError | None = None
    clarify: dict | None = None
    result: dict | None = None
    timings: dict | None = None
    created_at: float
    started_at: float | None = None
    finished_at: float | None = None


class ThreadView(BaseModel):
    thread_id: str
    created_at: float
    updated_at: float
    jobs: list[dict]
    latest: JobView | None = None


class HealthOut(BaseModel):
    status: str


class CancelOut(BaseModel):
    ok: bool
    cancelled: int
    cancelling: int


class PublicConfigOut(BaseModel):
    map_key: str


class EditIn(BaseModel):
    """结果页清单编辑请求（不调 LLM）。"""

    client_msg_id: str = Field(min_length=1, max_length=64)
    op: str = Field(min_length=1, max_length=32)
    poi_id: str | None = Field(default=None, max_length=128)
    day: int | None = None
    position: int | None = None
    kind: str | None = Field(default=None, max_length=16)
    amount: float | None = None
    name: str | None = Field(default=None, max_length=80)


class EditOptionsOut(BaseModel):
    locks: list[dict]
    candidates: list[dict]
    manual_costs: dict | None = None
