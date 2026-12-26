"""FastAPI 后端测试：任务提交、幂等、并发、追问恢复、超时与重启恢复（全离线）。"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from langgraph.types import Command

from app.api.main import create_app
from app.api.service import INTERNAL_MESSAGE, INTERRUPTED_MESSAGE, JobService, TIMEOUT_MESSAGE


class _FakeState:
    def __init__(self, values=None, interrupts=None):
        self.values = dict(values or {})
        self.interrupts = list(interrupts or [])


class FakeGraph:
    """按 step 脚本模拟 LangGraph：chunks 逐段产出，state 作为 stream 结束后的快照。"""

    def __init__(self, steps):
        self.steps = list(steps)
        self.calls = []
        self.values = {}
        self.interrupts = []

    def get_state(self, config):
        return _FakeState(self.values, self.interrupts)

    def stream(self, graph_input, config=None, stream_mode="updates"):
        self.calls.append(graph_input)
        step = self.steps.pop(0)
        if step.get("delay"):
            time.sleep(step["delay"])
        if step.get("gate") is not None:
            step["gate"].wait(timeout=3)
        if step.get("raise"):
            raise RuntimeError(step["raise"])
        interrupted = False
        for chunk in step.get("chunks", []):
            if "__interrupt__" in chunk:
                interrupted = True
                yield {"__interrupt__": [SimpleNamespace(value=chunk["__interrupt__"])]}
            else:
                yield chunk
        self.values = dict(step.get("state", {}))
        self.interrupts = [object()] if interrupted else []


@contextmanager
def api_with(tmp_path, graph, **kw):
    svc = JobService(tmp_path / "tripick.db", graph_builder=lambda: graph, **kw)
    try:
        # API 测试不依赖本地是否构建过前端：显式指向不存在的 dist，保持 `/` → `/docs` 的旧行为
        with TestClient(create_app(service=svc, frontend_dist=tmp_path / "no-dist")) as client:
            yield client, svc
    finally:
        svc.close()


def _wait(fn, timeout=3.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = fn()
        if value:
            return value
        time.sleep(0.01)
    raise AssertionError("等待超时")


def _post(client, thread_id, message="12月25日去杭州玩两天，预算3000，一个人", client_msg_id="m1"):
    return client.post(f"/api/threads/{thread_id}/messages",
                       json={"message": message, "client_msg_id": client_msg_id})


def _job(client, job_id):
    return client.get(f"/api/jobs/{job_id}").json()


def _wait_status(client, job_id, statuses, timeout=3.0):
    return _wait(lambda: (lambda v: v if v.get("status") in statuses else None)(_job(client, job_id)),
                 timeout=timeout)


def test_health_and_validation(tmp_path):
    graph = FakeGraph([])
    with api_with(tmp_path, graph) as (client, _):
        assert client.get("/healthz").json() == {"status": "ok"}
        assert client.get("/", follow_redirects=False).status_code in (302, 307)
        assert client.get("/docs").status_code == 200
        r = client.get("/api/threads/no-such-thread")
        assert r.status_code == 404 and r.json()["detail"]["code"] == "thread_not_found"
        r = client.get("/api/jobs/no-such-job")
        assert r.status_code == 404 and r.json()["detail"]["code"] == "job_not_found"
        r = client.get("/api/threads/bad id!")
        assert r.status_code == 422
        r = client.post("/api/threads/thread-1/messages", json={"message": "", "client_msg_id": "m1"})
        assert r.status_code == 422
        r = _post(client, "thread-1", message="   ")
        assert r.status_code == 422 and r.json()["detail"]["code"] == "empty_message"
        r = client.post("/api/threads/thread-1/messages",
                        json={"message": "你好", "client_msg_id": "   "})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "empty_client_msg_id"


def test_submit_done_result_snapshot_and_thread_history(tmp_path):
    step = {
        "chunks": [{"parse": {"stage": "parse"}}, {"kb_match": {"stage": "kb_match"}},
                   {"compose": {"stage": "compose"}}],
        "state": {"reply": "杭州两天的行程排好了。", "stage": "done",
                  "itinerary": {"days": [{"day": 1}], "totals": {"spot_count": 4}},
                  "budget": {"estimated_total": 520}, "kb": {"city": "杭州", "spots": []},
                  "evidence": [{"ev_id": "ev_0001"}], "raw_candidates": [{"name": "不应落库"}]},
    }
    graph = FakeGraph([step])
    with api_with(tmp_path, graph) as (client, _):
        r = _post(client, "thread-done-1")
        assert r.status_code == 202
        accepted = r.json()
        assert accepted["status"] == "pending" and accepted["thread_id"] == "thread-done-1"
        view = _wait_status(client, accepted["job_id"], ("done",))
        assert view["stage"] == "done" and view["result"]["reply"] == "杭州两天的行程排好了。"
        assert view["result"]["itinerary"]["totals"]["spot_count"] == 4
        assert "evidence" not in view["result"] and "raw_candidates" not in view["result"]
        assert view["error"] is None and view["started_at"] and view["finished_at"]
        assert isinstance(graph.calls[0], dict)
        assert graph.calls[0]["messages"][0]["content"] == "12月25日去杭州玩两天，预算3000，一个人"

        hist = client.get("/api/threads/thread-done-1").json()
        assert len(hist["jobs"]) == 1 and hist["jobs"][0]["status"] == "done"
        assert hist["latest"]["job_id"] == accepted["job_id"]
        assert hist["latest"]["result"]["reply"] == "杭州两天的行程排好了。"


def test_idempotent_same_client_msg_returns_same_job(tmp_path):
    graph = FakeGraph([{"chunks": [{"compose": {}}], "state": {"reply": "好了。", "stage": "done"}}])
    with api_with(tmp_path, graph) as (client, _):
        r1 = _post(client, "thread-idem-1", client_msg_id="same-1")
        r2 = _post(client, "thread-idem-1", client_msg_id="same-1")
        assert r1.status_code == r2.status_code == 202
        assert r1.json()["job_id"] == r2.json()["job_id"]
        _wait_status(client, r1.json()["job_id"], ("done",))
        time.sleep(0.05)
        assert len(graph.calls) == 1


def test_conflict_when_thread_busy_then_recovers(tmp_path):
    import threading
    gate = threading.Event()
    graph = FakeGraph([
        {"gate": gate, "chunks": [{"compose": {}}], "state": {"reply": "第一条好了。", "stage": "done"}},
        {"chunks": [{"compose": {}}], "state": {"reply": "第二条好了。", "stage": "done"}},
    ])
    with api_with(tmp_path, graph) as (client, _):
        r1 = _post(client, "thread-busy-1", message="第一句", client_msg_id="c1")
        job1 = r1.json()["job_id"]
        _wait_status(client, job1, ("running",))
        r2 = _post(client, "thread-busy-1", message="第二句", client_msg_id="c2")
        assert r2.status_code == 409
        assert r2.json()["detail"]["code"] == "thread_busy"
        gate.set()
        _wait_status(client, job1, ("done",))
        r3 = _post(client, "thread-busy-1", message="第二句", client_msg_id="c2")
        assert r3.status_code == 202
        view3 = _wait_status(client, r3.json()["job_id"], ("done",))
        assert view3["result"]["reply"] == "第二条好了。"


def test_clarify_then_resume_and_persist(tmp_path):
    payload = {"round": 1, "max_rounds": 2,
               "questions": [{"field": "budget_total", "text": "这次总预算大概多少呢？"}]}
    graph = FakeGraph([
        {"chunks": [{"parse": {"stage": "parse"}}, {"__interrupt__": payload}],
         "state": {"missing": ["budget_total"]}},
        {"chunks": [{"parse": {"stage": "parse"}}, {"compose": {"stage": "compose"}}],
         "state": {"reply": "预算两千的行程排好了。", "stage": "done"}},
    ])
    with api_with(tmp_path, graph) as (client, _):
        r1 = _post(client, "thread-clarify-1", message="周末去深圳", client_msg_id="c1")
        v1 = _wait_status(client, r1.json()["job_id"], ("waiting_clarify",))
        assert v1["clarify"] == payload and v1["stage"] == "clarify"
        assert v1["result"] is None
        r2 = _post(client, "thread-clarify-1", message="预算两千", client_msg_id="c2")
        v2 = _wait_status(client, r2.json()["job_id"], ("done",))
        assert v2["result"]["reply"] == "预算两千的行程排好了。"
        assert isinstance(graph.calls[1], Command)
        assert graph.calls[1].resume == "预算两千"
        hist = client.get("/api/threads/thread-clarify-1").json()
        assert [j["status"] for j in hist["jobs"]] == ["done", "waiting_clarify"]


def test_graph_error_maps_to_failed_with_friendly_reply(tmp_path):
    graph = FakeGraph([{
        "chunks": [{"research": {"stage": "error"}}],
        "state": {"error": "search_failed", "stage": "error",
                  "reply": "网页搜索今天的额度用完了，先排不了。"},
    }])
    with api_with(tmp_path, graph) as (client, _):
        r = _post(client, "thread-error-1")
        view = _wait_status(client, r.json()["job_id"], ("failed",))
        assert view["error"] == {"code": "search_failed",
                                 "message": "网页搜索今天的额度用完了，先排不了。"}
        assert view["result"]["reply"] == "网页搜索今天的额度用完了，先排不了。"
        assert view["result"]["error"] == "search_failed"


def test_unhandled_exception_is_redacted(tmp_path):
    graph = FakeGraph([{"raise": "secret internal connection string"}])
    with api_with(tmp_path, graph) as (client, _):
        r = _post(client, "thread-crash-1")
        view = _wait_status(client, r.json()["job_id"], ("failed",))
        assert view["error"] == {"code": "internal_error", "message": INTERNAL_MESSAGE}
        assert "secret" not in str(view)
        assert view["result"] is None


def test_timeout_watchdog_marks_failed_and_late_result_cannot_overwrite(tmp_path):
    graph = FakeGraph([{"delay": 0.35, "chunks": [{"compose": {}}],
                        "state": {"reply": "迟到的结果", "stage": "done"}}])
    with api_with(tmp_path, graph, run_timeout=0.12) as (client, _):
        r = _post(client, "thread-timeout-1")
        view = _wait_status(client, r.json()["job_id"], ("failed",))
        assert view["error"] == {"code": "timeout", "message": TIMEOUT_MESSAGE}
        time.sleep(0.4)
        again = _job(client, r.json()["job_id"])
        assert again["status"] == "failed" and again["error"]["code"] == "timeout"
        assert again["result"] is None


def test_job_times_out_by_background_watchdog_without_any_poll(tmp_path):
    """#3：即使前端不再轮询，后端自己的看门狗也会到点把任务标成 timeout（不留僵死 running）。"""
    graph = FakeGraph([{"delay": 0.35, "chunks": [{"compose": {}}],
                        "state": {"reply": "迟到的结果", "stage": "done"}}])
    svc = JobService(tmp_path / "tripick.db", graph_builder=lambda: graph, run_timeout=0.12)
    try:
        job, _ = svc.submit("thread-bg-timeout-1", "测试", "m1")
        deadline = time.time() + 1.5
        row = svc.store.get_job(job["job_id"])
        while time.time() < deadline and row["status"] != "failed":
            time.sleep(0.02)
            row = svc.store.get_job(job["job_id"])
        assert row["status"] == "failed" and row["error_code"] == "timeout"
        time.sleep(0.32)  # 等迟到的执行线程结束，确认不能覆盖已失败状态
        again = svc.store.get_job(job["job_id"])
        assert again["status"] == "failed" and again["error_code"] == "timeout"
        assert again["result_json"] is None
    finally:
        svc.close()


def test_startup_recovery_marks_stale_jobs_interrupted(tmp_path):
    db_path = tmp_path / "tripick.db"
    svc1 = JobService(db_path, graph_builder=lambda: FakeGraph([]))
    job, existed = svc1.store.create_job("thread-stale-1", "c1", "上次没跑完")
    assert existed is False and job["status"] == "pending"
    svc1.close()

    svc2 = JobService(db_path, graph_builder=lambda: FakeGraph([]))
    try:
        with TestClient(create_app(service=svc2)) as client:
            view = _job(client, job["job_id"])
            assert view["status"] == "failed"
            assert view["error"] == {"code": "interrupted", "message": INTERRUPTED_MESSAGE}
    finally:
        svc2.close()


def test_parallel_different_threads_run_concurrently(tmp_path):
    import threading
    gate = threading.Event()
    graph = FakeGraph([
        {"gate": gate, "chunks": [{"compose": {}}], "state": {"reply": "A", "stage": "done"}},
        {"gate": gate, "chunks": [{"compose": {}}], "state": {"reply": "B", "stage": "done"}},
    ])
    with api_with(tmp_path, graph, max_workers=2) as (client, _):
        a = _post(client, "thread-par-a", message="A", client_msg_id="a1").json()["job_id"]
        b = _post(client, "thread-par-b", message="B", client_msg_id="b1").json()["job_id"]
        _wait_status(client, a, ("running",))
        _wait_status(client, b, ("running",))
        gate.set()
        assert _wait_status(client, a, ("done",))["result"]["reply"] in ("A", "B")
        assert _wait_status(client, b, ("done",))["result"]["reply"] in ("A", "B")


def test_api_with_real_sqlite_graph_full_flow_and_feedback(tmp_path, monkeypatch):
    """API + 真 LangGraph + SqliteSaver + 假模型：一次完整形成 + 同一 thread 反馈重选。"""
    from tests.test_agent_graph import FakeLLM, NAMES, _picks, _setup_env

    future = (time.strftime("%Y-%m-%d", time.localtime(time.time() + 10 * 86400)))
    fake_llm = FakeLLM(
        parse_queue=[{"city": "深圳", "days": 2, "start_date": future,
                      "budget_total": 2000, "party": "solo",
                      "interests": [], "must_go": []}],
        select_queue=[
            {"picks": _picks(list(NAMES)), "summary": "安排市区经典景点。"},
            {"picks": _picks(list(NAMES)[:7]), "summary": "少去一个点，节奏放慢。"},
        ],
    )
    _setup_env(monkeypatch, fake_llm)
    svc = JobService(tmp_path / "tripick.db")
    try:
        with TestClient(create_app(service=svc)) as client:
            r1 = _post(client, "thread-real-1", message="周末去深圳，预算两千，一个人，想吃沙井蚝",
                       client_msg_id="r1")
            assert r1.status_code == 202
            v1 = _wait_status(client, r1.json()["job_id"], ("done", "failed", "waiting_clarify"),
                              timeout=10)
            assert v1["status"] == "done", v1
            assert v1["result"]["itinerary"]["totals"]["spot_count"] == 8
            assert "深圳排了 2 天共 8 个景点" in v1["result"]["reply"]

            r2 = _post(client, "thread-real-1", message="太赶了，不想去欢乐谷",
                       client_msg_id="r2")
            assert r2.status_code == 202
            v2 = _wait_status(client, r2.json()["job_id"], ("done", "failed"),
                              timeout=10)
            assert v2["status"] == "done", v2
            assert v2["result"]["itinerary"]["totals"]["spot_count"] == 7
            names = [it["name"] for d in v2["result"]["itinerary"]["days"] for it in d["items"]]
            assert "欢乐谷" not in names
            assert "深圳排了 2 天共 7 个景点" in v2["result"]["reply"]

            hist = client.get("/api/threads/thread-real-1").json()
            assert len(hist["jobs"]) == 2 and hist["latest"]["job_id"] == r2.json()["job_id"]
    finally:
        svc.close()


def test_cancel_pending_job_frees_slot_and_marks_cancelled(tmp_path):
    import threading
    gate = threading.Event()
    graph = FakeGraph([
        {"gate": gate, "chunks": [{"parse": {"stage": "parse"}}],
         "state": {"reply": "A", "stage": "done"}},
        {"chunks": [{"compose": {"stage": "compose"}}],
         "state": {"reply": "B", "stage": "done"}},
    ])
    with api_with(tmp_path, graph, max_workers=1) as (client, _):
        a = _post(client, "thread-a", message="A", client_msg_id="a1").json()["job_id"]
        _wait_status(client, a, ("running",))
        b = _post(client, "thread-b", message="B", client_msg_id="b1").json()["job_id"]
        assert _job(client, b)["status"] == "pending"

        r = client.post("/api/threads/thread-b/cancel")
        assert r.status_code == 200 and r.json() == {"ok": True, "cancelled": 1, "cancelling": 0}
        vb = _job(client, b)
        assert vb["status"] == "cancelled" and vb["finished_at"]
        assert vb["error"]["code"] == "cancelled" and vb["result"] is None

        # 排队任务取消后：同会话立即可再发（唯一活跃约束已释放），不会再 409
        r2 = _post(client, "thread-b", message="B2", client_msg_id="b2")
        assert r2.status_code == 202

        gate.set()
        assert _wait_status(client, a, ("done",))["result"]["reply"] == "A"
        v2 = _wait_status(client, r2.json()["job_id"], ("done",))
        assert v2["result"]["reply"] == "B"

        # 已结束/无活跃任务的会话再取消：幂等成功、计数为 0
        assert client.post("/api/threads/thread-b/cancel").json() == {
            "ok": True, "cancelled": 0, "cancelling": 0}


class _GateMidGraph:
    """第一次 stream：产出 parse 后卡在 gate，放行后再产出 compose（模拟节点之间可检查取消）。"""

    def __init__(self, gate):
        self.gate = gate
        self.values = {}
        self.interrupts = []

    def get_state(self, config):
        return _FakeState(self.values, self.interrupts)

    def stream(self, graph_input, config=None, stream_mode="updates"):
        yield {"parse": {"stage": "parse"}}
        self.gate.wait(timeout=3)
        yield {"compose": {"stage": "compose"}}
        self.values = {"reply": "不应写入的结果", "stage": "done"}


def test_cancel_running_job_finishes_as_cancelled_at_next_boundary(tmp_path):
    import threading
    gate = threading.Event()
    graph = _GateMidGraph(gate)
    with api_with(tmp_path, graph, max_workers=1) as (client, _):
        job = _post(client, "thread-run", message="A", client_msg_id="a1").json()["job_id"]
        _wait(lambda: _job(client, job)["stage"] == "parse")

        r = client.post("/api/threads/thread-run/cancel")
        assert r.status_code == 200 and r.json() == {"ok": True, "cancelled": 0, "cancelling": 1}
        # 协作式取消：当前节点没跑完时仍是 running，不是“点一下瞬间没”
        assert _job(client, job)["status"] == "running"

        gate.set()
        v = _wait_status(client, job, ("cancelled", "done", "failed"))
        assert v["status"] == "cancelled" and v["error"]["code"] == "cancelled"
        assert v["stage"] == "cancelled" and v["result"] is None

        # 取消后同一会话可继续再发；不会再返回 409
        r2 = _post(client, "thread-run", message="B", client_msg_id="b2")
        assert r2.status_code == 202
        v2 = _wait_status(client, r2.json()["job_id"], ("done",))
        assert v2["result"]["reply"] == "不应写入的结果"


def test_cancel_validation_and_public_config_never_leaks_server_keys(tmp_path, monkeypatch):
    monkeypatch.setenv("TENCENT_MAP_JS_KEY", "  js-public-key  ")
    monkeypatch.setenv("TENCENT_MAP_KEY", "server-secret-key")
    monkeypatch.setenv("ZHIPU_API_KEY", "zhipu-secret")
    monkeypatch.setenv("BOCHA_API_KEY", "bocha-secret")
    graph = FakeGraph([])
    with api_with(tmp_path, graph) as (client, _):
        r = client.get("/api/config")
        assert r.status_code == 200 and r.json() == {"map_key": "js-public-key"}
        assert "secret" not in r.text

        missing = client.post("/api/threads/no-such-thread/cancel")
        assert missing.status_code == 404
        assert missing.json()["detail"]["code"] == "thread_not_found"
        assert client.post("/api/threads/bad thread!/cancel").status_code == 422

        monkeypatch.delenv("TENCENT_MAP_JS_KEY", raising=False)
        assert client.get("/api/config").json() == {"map_key": ""}


def test_cancelled_job_survives_startup_recovery(tmp_path):
    from app.storage.jobs import JobStore

    store = JobStore(tmp_path / "t.db")
    job, _ = store.create_job("thread-x", "m1", "hi")
    assert store.cancel_pending(job["job_id"], "已取消") is True
    assert store.cancel_pending(job["job_id"], "已取消") is False  # 只对 pending 生效
    assert store.fail_stale("中断") == 0
    got = store.get_job(job["job_id"])
    assert got["status"] == "cancelled" and got["error_code"] == "cancelled"


def test_job_view_exposes_stage_timings(tmp_path):
    graph = FakeGraph([
        {"chunks": [{"parse": {"stage": "parse"}}, {"research": {"stage": "research"}},
                    {"compose": {"stage": "compose"}}],
         "state": {"reply": "好了", "stage": "done"}},
    ])
    with api_with(tmp_path, graph) as (client, _):
        job_id = _post(client, "thread-timing").json()["job_id"]
        view = _wait_status(client, job_id, ("done",))
        timings = view["timings"]
        assert isinstance(timings, dict)
        assert {"parse", "research", "compose"} <= set(timings)
        assert all(isinstance(v, (int, float)) and v >= 0 for v in timings.values())
        # 同一阶段的多次出现（重试/反馈）会累加而不是覆盖
        assert set(timings) <= {"parse", "research", "compose"}


def test_store_migrates_old_jobs_table_without_timings_column(tmp_path):
    import sqlite3
    from app.storage.jobs import JobStore

    db = tmp_path / "old.db"
    conn = sqlite3.connect(db)
    conn.executescript("""
        CREATE TABLE threads (thread_id TEXT PRIMARY KEY, created_at REAL NOT NULL, updated_at REAL NOT NULL);
        CREATE TABLE jobs (
            job_id TEXT PRIMARY KEY, thread_id TEXT NOT NULL, client_msg_id TEXT NOT NULL,
            message TEXT NOT NULL, status TEXT NOT NULL, stage TEXT,
            error_code TEXT, error_message TEXT, clarify_json TEXT, result_json TEXT,
            created_at REAL NOT NULL, started_at REAL, finished_at REAL,
            UNIQUE(thread_id, client_msg_id)
        );
    """)
    conn.close()
    store = JobStore(db)  # 打开旧库时自动补 timings_json 列
    job, _ = store.create_job("t-old", "m1", "hi")
    store.save_timings(job["job_id"], {"parse": 1.5})
    assert store.get_job(job["job_id"])["timings"] == {"parse": 1.5}
