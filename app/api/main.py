"""FastAPI 入口：四个接口（发消息 / 查任务 / 查会话 / 健康检查）。"""
from __future__ import annotations

import os
import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse

from app.agent.editing import EditError
from app.api import schemas
from app.api.service import JobService, job_view
from app.storage.jobs import ThreadBusy

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB = ROOT / "data" / "tripick.db"
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
EDIT_OPS = frozenset({"lock", "unlock", "remove", "add", "move", "optimize_day",
                      "set_cost", "set_hotel"})

BUSY_DETAIL = {"code": "thread_busy", "message": "上一条还在处理，请稍候。"}


def _check_id(value: str, name: str) -> None:
    if not ID_RE.fullmatch(value or ""):
        raise HTTPException(422, detail={"code": f"invalid_{name}",
                                         "message": f"{name} 只能包含字母、数字、下划线、连字符，长度 1–64。"})


def _frontend_dist(explicit: str | Path | None = None) -> Path | None:
    """找到已构建的前端目录（含 index.html）；未构建或不存在时返回 None。"""
    raw = explicit or os.environ.get("TRIPICK_FRONTEND_DIST") or (ROOT / "frontend" / "dist")
    dist = Path(raw)
    return dist if (dist / "index.html").is_file() else None


def create_app(db_path: str | Path | None = None, service: JobService | None = None,
               frontend_dist: str | Path | None = None) -> FastAPI:
    """构造应用；测试可注入临时 db_path、自定义 service 或伪造前端目录。"""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        owned = service is None
        svc = service or JobService(db_path or os.environ.get("TRIPICK_DB_PATH") or DEFAULT_DB)
        app.state.service = svc
        svc.recover_startup()
        try:
            yield
        finally:
            if owned:
                svc.close()

    app = FastAPI(title="拾程 Tripick API", version="0.19.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def svc_of(request: Request) -> JobService:
        return request.app.state.service

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        return JSONResponse(status_code=500, content={
            "detail": {"code": "internal_error", "message": "服务内部错误，请稍后重试。"}})

    @app.get("/healthz", response_model=schemas.HealthOut)
    def healthz(request: Request):
        try:
            svc_of(request).store.ping()
        except Exception:
            raise HTTPException(503, detail={"code": "db_unavailable",
                                             "message": "数据库暂时不可用。"}) from None
        return {"status": "ok"}

    @app.post("/api/threads/{thread_id}/messages", status_code=202,
              response_model=schemas.JobAccepted)
    def post_message(thread_id: str, body: schemas.MessageIn, request: Request):
        _check_id(thread_id, "thread_id")
        message = body.message.strip()
        client_msg_id = body.client_msg_id.strip()
        if not message:
            raise HTTPException(422, detail={"code": "empty_message", "message": "消息不能为空。"})
        if not client_msg_id:
            raise HTTPException(422, detail={"code": "empty_client_msg_id",
                                             "message": "client_msg_id 不能为空。"})
        try:
            job, _ = svc_of(request).submit(thread_id, message, client_msg_id)
        except ThreadBusy:
            raise HTTPException(409, detail=BUSY_DETAIL) from None
        return {"job_id": job["job_id"], "thread_id": thread_id, "status": job["status"]}

    @app.get("/api/jobs/{job_id}", response_model=schemas.JobView)
    def get_job(job_id: str, request: Request):
        _check_id(job_id, "job_id")
        job = svc_of(request).get_job(job_id)
        if job is None:
            raise HTTPException(404, detail={"code": "job_not_found", "message": "找不到这个任务。"})
        return job_view(job)

    @app.post("/api/threads/{thread_id}/cancel", response_model=schemas.CancelOut)
    def cancel_thread(thread_id: str, request: Request):
        _check_id(thread_id, "thread_id")
        result = svc_of(request).cancel_thread(thread_id)
        if result is None:
            raise HTTPException(404, detail={"code": "thread_not_found", "message": "找不到这个会话。"})
        return result

    @app.post("/api/threads/{thread_id}/edits", status_code=202,
              response_model=schemas.JobAccepted)
    def post_edit(thread_id: str, body: schemas.EditIn, request: Request):
        """结果页清单编辑：走 job 队列（幂等 client_msg_id、可取消、同会话唯一活跃）。"""
        _check_id(thread_id, "thread_id")
        client_msg_id = body.client_msg_id.strip()
        if not client_msg_id:
            raise HTTPException(422, detail={"code": "empty_client_msg_id",
                                             "message": "client_msg_id 不能为空。"})
        op = body.op.strip()
        if op not in EDIT_OPS:
            raise HTTPException(422, detail={"code": "edit_bad_op",
                                             "message": "不支持的调整操作。"})
        svc = svc_of(request)
        if svc.store.get_thread(thread_id) is None:
            raise HTTPException(404, detail={"code": "thread_not_found",
                                             "message": "找不到这个会话。"})
        payload = body.model_dump(exclude={"client_msg_id"}, exclude_none=True)
        payload["op"] = op
        try:
            job, _ = svc.submit_edit(thread_id, payload, client_msg_id)
        except ThreadBusy:
            raise HTTPException(409, detail=BUSY_DETAIL) from None
        return {"job_id": job["job_id"], "thread_id": thread_id, "status": job["status"]}

    @app.get("/api/threads/{thread_id}/edit-options", response_model=schemas.EditOptionsOut)
    def get_edit_options(thread_id: str, request: Request):
        """可添加的候选景点与当前锁定列表（结果页编辑弹层用）。"""
        _check_id(thread_id, "thread_id")
        try:
            opts = svc_of(request).get_edit_options(thread_id)
        except EditError as exc:
            raise HTTPException(409, detail={"code": exc.code, "message": exc.message}) from None
        if opts is None:
            raise HTTPException(404, detail={"code": "thread_not_found", "message": "找不到这个会话。"})
        return opts

    @app.get("/api/config", response_model=schemas.PublicConfigOut)
    def public_config():
        """前端运行期配置：只下发可公开的浏览器端地图 JS key，绝不返回后端密钥。"""
        return {"map_key": os.environ.get("TENCENT_MAP_JS_KEY", "").strip()}

    @app.get("/api/threads/{thread_id}", response_model=schemas.ThreadView)
    def get_thread(thread_id: str, request: Request):
        _check_id(thread_id, "thread_id")
        thread = svc_of(request).get_thread(thread_id)
        if thread is None:
            raise HTTPException(404, detail={"code": "thread_not_found", "message": "找不到这个会话。"})
        return {
            "thread_id": thread["thread_id"],
            "created_at": thread["created_at"],
            "updated_at": thread["updated_at"],
            "jobs": thread["jobs"],
            "latest": job_view(thread["latest"]),
        }

    # 前端静态托管放在最后：已存在的 /api、/docs、/openapi.json、/healthz 路由优先匹配。
    dist = _frontend_dist(frontend_dist)
    if dist is None:
        @app.get("/", include_in_schema=False)
        def index():
            return RedirectResponse("/docs")
    else:
        index_file = dist / "index.html"

        @app.get("/", include_in_schema=False)
        def index():
            return FileResponse(index_file, headers={"Cache-Control": "no-cache"})

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa(full_path: str):
            if full_path == "api" or full_path.startswith("api/"):
                raise HTTPException(404, detail={"code": "not_found", "message": "接口不存在。"})
            candidate = (dist / full_path).resolve()
            if candidate.is_file() and candidate.is_relative_to(dist.resolve()):
                if full_path.startswith("assets/"):
                    return FileResponse(candidate, headers={"Cache-Control": "public, max-age=31536000, immutable"})
                return FileResponse(candidate)
            # 前端路由（如 /s/{threadId} 分享页）刷新或直达时回退到 index.html
            return FileResponse(index_file, headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
