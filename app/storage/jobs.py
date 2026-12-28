"""SQLite 业务库：会话（threads）与任务（jobs）存取。"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS threads (
    thread_id TEXT PRIMARY KEY,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    thread_id TEXT NOT NULL,
    client_msg_id TEXT NOT NULL,
    message TEXT NOT NULL,
    status TEXT NOT NULL,
    stage TEXT,
    kind TEXT NOT NULL DEFAULT 'chat',
    error_code TEXT,
    error_message TEXT,
    clarify_json TEXT,
    result_json TEXT,
    created_at REAL NOT NULL,
    started_at REAL,
    finished_at REAL,
    UNIQUE(thread_id, client_msg_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_jobs_active
    ON jobs(thread_id) WHERE status IN ('pending', 'running');
"""
# 旧库平滑加列：每个节点耗时（秒），由服务在任务结束时写入
_TIMINGS_COLUMN = "timings_json TEXT"


class ThreadBusy(RuntimeError):
    """同一会话已有 pending/running 任务。"""


class JobStore:
    """任务仓储；每次操作短连接、短事务，不跨网络调用持有事务。"""

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA)
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(jobs)").fetchall()}
            if "timings_json" not in cols:
                conn.execute(f"ALTER TABLE jobs ADD COLUMN {_TIMINGS_COLUMN}")
            if "kind" not in cols:
                conn.execute("ALTER TABLE jobs ADD COLUMN kind TEXT NOT NULL DEFAULT 'chat'")

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    @staticmethod
    def _job(row: sqlite3.Row | None) -> dict | None:
        if row is None:
            return None
        out = dict(row)
        out["clarify"] = json.loads(out.pop("clarify_json")) if out.get("clarify_json") else None
        out["result"] = json.loads(out.pop("result_json")) if out.get("result_json") else None
        out["timings"] = json.loads(out.pop("timings_json")) if out.get("timings_json") else None
        return out

    def ping(self) -> bool:
        with self._connect() as conn:
            conn.execute("SELECT 1").fetchone()
        return True

    def get_thread(self, thread_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT thread_id, created_at, updated_at FROM threads WHERE thread_id = ?",
                (thread_id,),
            ).fetchone()
        return dict(row) if row else None

    def create_job(self, thread_id: str, client_msg_id: str, message: str,
                   kind: str = "chat") -> tuple[dict, bool]:
        """新建任务；同 (thread_id, client_msg_id) 已存在则返回旧任务（幂等）。

        kind: chat（发消息走图）/ edit（结果页清单编辑，不调 LLM）。
        返回 (job, existed)。同会话已有 pending/running 时抛 ThreadBusy。
        """
        now = time.time()
        job_id = uuid.uuid4().hex
        with self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO threads(thread_id, created_at, updated_at) VALUES (?, ?, ?)",
                (thread_id, now, now),
            )
            row = conn.execute(
                "SELECT * FROM jobs WHERE thread_id = ? AND client_msg_id = ?",
                (thread_id, client_msg_id),
            ).fetchone()
        if row is not None:
            return self._job(row), True

        try:
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO jobs(job_id, thread_id, client_msg_id, message, status, stage, kind, "
                    "created_at) VALUES (?, ?, ?, ?, 'pending', 'queued', ?, ?)",
                    (job_id, thread_id, client_msg_id, message, kind, now),
                )
                conn.execute("UPDATE threads SET updated_at = ? WHERE thread_id = ?", (now, thread_id))
        except sqlite3.IntegrityError:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT * FROM jobs WHERE thread_id = ? AND client_msg_id = ?",
                    (thread_id, client_msg_id),
                ).fetchone()
            if row is not None:
                return self._job(row), True
            raise ThreadBusy("该会话已有任务正在处理") from None

        with self._connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
        return self._job(row), False

    def claim(self, job_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE jobs SET status = 'running', stage = 'starting', started_at = ? "
                "WHERE job_id = ? AND status = 'pending'",
                (time.time(), job_id),
            )
            return cur.rowcount == 1

    def update_stage(self, job_id: str, stage: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE jobs SET stage = ? WHERE job_id = ? AND status = 'running'",
                (stage, job_id),
            )

    def finish(self, job_id: str, status: str, *, stage: str | None = None,
               error_code: str | None = None, error_message: str | None = None,
               clarify: dict | None = None, result: dict | None = None) -> bool:
        """结束任务（done / failed / waiting_clarify）；只允许从 running 结束一次。"""
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE jobs SET status = ?, stage = COALESCE(?, stage), error_code = ?, "
                "error_message = ?, clarify_json = ?, result_json = ?, finished_at = ? "
                "WHERE job_id = ? AND status = 'running'",
                (
                    status, stage, error_code, error_message,
                    json.dumps(clarify, ensure_ascii=False) if clarify is not None else None,
                    json.dumps(result, ensure_ascii=False) if result is not None else None,
                    time.time(), job_id,
                ),
            )
            return cur.rowcount == 1

    def list_active(self, thread_id: str) -> list[dict]:
        """该会话还在排队或运行中的任务（最多一个，按规范唯一索引只允许一个）。"""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM jobs WHERE thread_id = ? AND status IN ('pending', 'running') "
                "ORDER BY created_at ASC",
                (thread_id,),
            ).fetchall()
        return [self._job(r) for r in rows]

    def cancel_pending(self, job_id: str, message: str) -> bool:
        """把还在排队的任务直接置为 cancelled，释放并发约束；只对 pending 生效。"""
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE jobs SET status = 'cancelled', stage = 'cancelled', error_code = 'cancelled', "
                "error_message = ?, finished_at = ? WHERE job_id = ? AND status = 'pending'",
                (message, time.time(), job_id),
            )
            return cur.rowcount == 1

    def timeout_job(self, job_id: str, message: str, *, cutoff: float) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE jobs SET status = 'failed', stage = 'error', error_code = 'timeout', "
                "error_message = ?, finished_at = ? "
                "WHERE job_id = ? AND status = 'running' AND started_at IS NOT NULL AND started_at <= ?",
                (message, time.time(), job_id, cutoff),
            )
            return cur.rowcount == 1

    def fail_stale(self, message: str, error_code: str = "interrupted") -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE jobs SET status = 'failed', stage = 'error', error_code = ?, "
                "error_message = ?, finished_at = ? WHERE status IN ('pending', 'running')",
                (error_code, message, time.time()),
            )
            return cur.rowcount

    def save_timings(self, job_id: str, timings: dict) -> None:
        """保存各节点耗时（秒）；只做观测，不影响任务状态。"""
        with self._connect() as conn:
            conn.execute(
                "UPDATE jobs SET timings_json = ? WHERE job_id = ?",
                (json.dumps(timings, ensure_ascii=False), job_id),
            )

    def get_job(self, job_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
        return self._job(row)

    def list_jobs(self, thread_id: str, limit: int = 10) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM jobs WHERE thread_id = ? ORDER BY created_at DESC, job_id DESC LIMIT ?",
                (thread_id, limit),
            ).fetchall()
        return [self._job(r) for r in rows]
