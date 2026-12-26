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
