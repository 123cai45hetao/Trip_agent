"""任务服务：提交、后台执行 LangGraph、查询、超时看门狗与启动恢复。"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from app.agent import editing
from app.agent.editing import EditError
from app.agent.graph import build_graph
from app.storage.jobs import JobStore

RUN_TIMEOUT_SEC = 240.0
RUNNER_WORKERS = 2
INTERNAL_MESSAGE = "处理时出了点问题，请稍后重试。"
TIMEOUT_MESSAGE = "这次处理超过 4 分钟还没完成，先停下来了，请稍后重试。"
INTERRUPTED_MESSAGE = "服务重启中断了上次处理，请重新发送。"
CANCEL_MESSAGE = "已取消这次生成，重新开始吧。"

# 只把前端渲染需要的字段写入 jobs.result_json（不存大段证据候选）
SNAPSHOT_FIELDS = (
    "reply", "notice", "error", "warnings", "diagnostics", "itinerary", "budget",
    "weather", "citations", "lodgings", "assumptions", "constraints", "kb",
    "search_queries", "stage",
)


def _stage_timings(marks: list[tuple[str, float]]) -> dict:
    """把按完成顺序记录的 (节点, 距上一个节点完成秒数) 合并成 {节点: 累计秒数}。"""
    out: dict[str, float] = {}
    for node, delta in marks:
        out[node] = round(out.get(node, 0.0) + max(0.0, float(delta)), 2)
    return out


def _snapshot(state: dict) -> dict:
    out = {k: state.get(k) for k in SNAPSHOT_FIELDS if state.get(k) is not None}
    # 结果页编辑状态（锁 + 手填预算）：更新很小，随结果快照一起返回，刷新/接力都能恢复
    out["edit"] = {
        "locks": state.get("locks") or [],
        "manual_costs": state.get("manual_costs") or {},
    }
    return out


def job_view(job: dict | None) -> dict | None:
    """把仓储行转成 API 输出视图。"""
    if not job:
        return None
    err = None
    if job.get("error_code"):
        err = {"code": job["error_code"], "message": job.get("error_message") or "处理没成功。"}
    return {
        "job_id": job["job_id"],
        "thread_id": job["thread_id"],
        "status": job["status"],
        "stage": job.get("stage"),
        "error": err,
        "clarify": job.get("clarify"),
        "result": job.get("result"),
        "timings": job.get("timings"),
        "created_at": job["created_at"],
        "started_at": job.get("started_at"),
        "finished_at": job.get("finished_at"),
    }


class JobService:
    """FastAPI 的唯一业务入口；图与提示词仍复用 app.agent。"""

    def __init__(self, db_path: str | Path, *, graph_builder=None,
                 max_workers: int = RUNNER_WORKERS, run_timeout: float = RUN_TIMEOUT_SEC):
        self.store = JobStore(db_path)
        self.run_timeout = float(run_timeout)
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="tripick-job")
        self._cancel_lock = threading.Lock()
        self._cancel_requested: set[str] = set()
        self._conn: sqlite3.Connection | None = None
        if graph_builder is None:
            self._conn = sqlite3.connect(str(db_path), check_same_thread=False, timeout=5.0)
            self._conn.execute("PRAGMA busy_timeout=5000")
            saver = SqliteSaver(self._conn)
            saver.setup()
            self.graph = build_graph(saver)
        else:
            self.graph = graph_builder()

    def close(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def recover_startup(self) -> int:
        """启动恢复：上次进程遗留的 pending/running 一律标记中断失败。"""
        return self.store.fail_stale(INTERRUPTED_MESSAGE)

    def submit(self, thread_id: str, message: str, client_msg_id: str) -> tuple[dict, bool]:
        job, existed = self.store.create_job(thread_id, client_msg_id, message)
        if not existed:
            self._executor.submit(self._run_job, job["job_id"])
        return job, existed

    def submit_edit(self, thread_id: str, payload: dict, client_msg_id: str) -> tuple[dict, bool]:
        """提交一次结果页清单编辑（不调 LLM，走同一队列/幂等/取消/唯一活跃约束）。"""
        message = json.dumps(payload, ensure_ascii=False)
        job, existed = self.store.create_job(thread_id, client_msg_id, message, kind="edit")
        if not existed:
            self._executor.submit(self._run_job, job["job_id"])
        return job, existed

    def _state_of(self, thread_id: str) -> dict:
        cfg = {"configurable": {"thread_id": thread_id}}
        snapshot = self.graph.get_state(cfg)
        values = getattr(snapshot, "values", None) if snapshot is not None else None
        return dict(values) if values else {}

    def get_edit_options(self, thread_id: str) -> dict | None:
        """可添加候选与锁定列表；会话不存在返回 None，没有行程抛 EditError(edit_no_trip)。"""
        if self.store.get_thread(thread_id) is None:
            return None
        state = self._state_of(thread_id)
        itinerary = state.get("itinerary")
        if not isinstance(itinerary, dict) or not itinerary.get("days"):
            raise EditError("edit_no_trip", "还没有可调整的行程，先生成一版吧。")
        return editing.edit_options(state)

    def cancel_thread(self, thread_id: str) -> dict | None:
        """取消该会话的活跃任务；会话不存在返回 None。

        - pending：立刻置 cancelled 并释放并发/唯一活跃约束；
        - running：记取消标记，由 _run_job 在下一节点边界收尾为 cancelled
          （Python 线程不能硬杀，当前节点跑完才停）。
        """
        if self.store.get_thread(thread_id) is None:
            return None
        cancelled = cancelling = 0
        for job in self.store.list_active(thread_id):
            job_id = job["job_id"]
            if self.store.cancel_pending(job_id, CANCEL_MESSAGE):
                cancelled += 1
                continue
            fresh = self.store.get_job(job_id)
            if fresh and fresh["status"] == "running":
                with self._cancel_lock:
                    self._cancel_requested.add(job_id)
                cancelling += 1
        return {"ok": True, "cancelled": cancelled, "cancelling": cancelling}

    def _is_cancel_requested(self, job_id: str) -> bool:
        with self._cancel_lock:
            return job_id in self._cancel_requested

    def _finish_cancelled(self, job_id: str) -> None:
        self.store.finish(job_id, "cancelled", stage="cancelled",
                          error_code="cancelled", error_message=CANCEL_MESSAGE)

    def get_job(self, job_id: str) -> dict | None:
        row = self.store.get_job(job_id)
        if row is None:
            return None
        if row["status"] == "running" and row.get("started_at"):
            if time.time() - row["started_at"] > self.run_timeout:
                self.store.timeout_job(job_id, TIMEOUT_MESSAGE,
                                       cutoff=time.time() - self.run_timeout)
                row = self.store.get_job(job_id)
        return row

    def get_thread(self, thread_id: str) -> dict | None:
        thread = self.store.get_thread(thread_id)
        if thread is None:
            return None
        jobs = self.store.list_jobs(thread_id, limit=10)
        if jobs and jobs[0]["status"] == "running":
            self.get_job(jobs[0]["job_id"])
            jobs = self.store.list_jobs(thread_id, limit=10)
        summaries = [
            {"job_id": j["job_id"], "status": j["status"], "stage": j.get("stage"),
             "created_at": j["created_at"]}
            for j in jobs
        ]
        latest = self.store.get_job(jobs[0]["job_id"]) if jobs else None
        return {
            **thread,
            "jobs": summaries,
            "latest": latest,
        }

    def _timeout_job(self, job_id: str) -> None:
        """独立看门狗：不再依赖前端轮询触发，到点直接把仍在 running 的任务标失败。"""
        try:
            self.store.timeout_job(job_id, TIMEOUT_MESSAGE,
                                   cutoff=time.time() - self.run_timeout)
        except Exception:
            pass

    def _run_job(self, job_id: str) -> None:
        job = self.store.get_job(job_id)
        if not job or job["status"] != "pending":
            return
        if not self.store.claim(job_id):
            return
        timer = threading.Timer(self.run_timeout, self._timeout_job, args=(job_id,))
        timer.daemon = True
        timer.start()
        marks: list[tuple[str, float]] = []
        t_mark = time.time()
        try:
            if job.get("kind") == "edit":
                self._run_edit(job_id, job)
                return
            cfg = {"configurable": {"thread_id": job["thread_id"]}}
            snapshot = self.graph.get_state(cfg)
            pending_interrupt = bool(getattr(snapshot, "interrupts", None))
            graph_input = (Command(resume=job["message"]) if pending_interrupt
                           else {"messages": [{"role": "user", "content": job["message"]}]})
            interrupt_payload = None
            stopped_by_cancel = False
            for chunk in self.graph.stream(graph_input, config=cfg, stream_mode="updates"):
                if self._is_cancel_requested(job_id):
                    stopped_by_cancel = True
                    break
                if "__interrupt__" in chunk:
                    first = chunk["__interrupt__"][0]
                    interrupt_payload = getattr(first, "value", first)
                    continue
                for node in chunk:
                    if isinstance(node, str):
                        self.store.update_stage(job_id, node)
                        now = time.time()
                        marks.append((node, now - t_mark))
                        t_mark = now
            if stopped_by_cancel or self._is_cancel_requested(job_id):
                self._finish_cancelled(job_id)
                return
            if interrupt_payload is not None:
                self.store.finish(job_id, "waiting_clarify", stage="clarify",
                                  clarify=interrupt_payload)
                return
            state_obj = self.graph.get_state(cfg)
            state = dict(state_obj.values) if state_obj and state_obj.values else {}
            self._finish_from_state(job_id, state)
        except Exception:
            if self._is_cancel_requested(job_id):
                self._finish_cancelled(job_id)
            else:
                self.store.finish(job_id, "failed", stage="error", error_code="internal_error",
                                  error_message=INTERNAL_MESSAGE)
        finally:
            timer.cancel()
            with self._cancel_lock:
                self._cancel_requested.discard(job_id)
            if marks:
                try:
                    self.store.save_timings(job_id, _stage_timings(marks))
                except Exception:
                    pass

    def _run_edit(self, job_id: str, job: dict) -> None:
        """结果页清单编辑：读 checkpoint → apply_edit → update_state 写回 → done 快照。

        不调 LLM；失败直接 failed（带中文 error.message，error.code 为 edit_*）。
        """
        try:
            payload = json.loads(job.get("message") or "{}")
        except Exception:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        self.store.update_stage(job_id, "edit")
        if self._is_cancel_requested(job_id):
            self._finish_cancelled(job_id)
            return
        try:
            state = self._state_of(job["thread_id"])
        except Exception:
            state = {}
        try:
            update = editing.apply_edit(state, payload)
        except EditError as exc:
            self.store.finish(job_id, "failed", stage="edit",
                              error_code=exc.code, error_message=exc.message)
            return
        except Exception:
            self.store.finish(job_id, "failed", stage="edit",
                              error_code="internal_error", error_message=INTERNAL_MESSAGE)
            return
        if self._is_cancel_requested(job_id):
            self._finish_cancelled(job_id)
            return
        # 清单编辑是安静更新：界面直接用锁/预算/时间轴呈现结果，不再往「拾程说」里塞
        # “已记录… / 已锁定…”这类播报，所以把 reply 清空（前端据此隐藏回复气泡）
        values = {**update, "reply": "", "stage": "done", "error": None, "notice": None}
        cfg = {"configurable": {"thread_id": job["thread_id"]}}
        try:
            # as_node="compose"：compose 的下一步是 END，写回后不会留下待执行的节点
            self.graph.update_state(cfg, values, as_node="compose")
        except Exception:
            self.store.finish(job_id, "failed", stage="edit",
                              error_code="internal_error", error_message=INTERNAL_MESSAGE)
            return
        result = _snapshot({**state, **values})
        self.store.finish(job_id, "done", stage="edit", result=result)

    def _finish_from_state(self, job_id: str, state: dict) -> None:
        if state.get("error"):
            self.store.finish(
                job_id, "failed", stage=state.get("stage") or "error",
                error_code=str(state["error"]),
                error_message=str(state.get("reply") or "处理没成功，请稍后再试。"),
                result=_snapshot(state),
            )
            return
        self.store.finish(job_id, "done", stage=state.get("stage") or "done",
                          result=_snapshot(state))
