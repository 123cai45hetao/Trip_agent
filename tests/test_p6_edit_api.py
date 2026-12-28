"""P6 结果页清单编辑接口测试：edits / edit-options / 编辑 job / 锁定与换一批整合。

全部离线：矩阵/折线/酒店搜索都替换成假实现，LLM 只在真实图流程测试里用 FakeLLM。
"""
from __future__ import annotations

import json
import threading
import time
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.agent import editing
from app.api.main import create_app
from app.api.service import JobService
from tests.test_p6_edit import _fake_geom, _fake_matrix, _make_state


class EditGraph:
    """假图：支持 get_state / update_state / stream，供 API 层与编辑执行器测试。"""

    def __init__(self, state=None, steps=None):
        self.values = dict(state or {})
        self.interrupts = []
        self.steps = list(steps or [])
        self.stream_calls = []
        self.updates = []

    def get_state(self, config):
        return SimpleNamespace(values=dict(self.values), interrupts=list(self.interrupts))

    def update_state(self, config, values, as_node=None):
        self.updates.append({"as_node": as_node, "values": dict(values)})
        self.values = {**self.values, **values}

    def stream(self, graph_input, config=None, stream_mode="updates"):
        self.stream_calls.append(graph_input)
        step = self.steps.pop(0)
        gate = step.get("gate")
        if gate is not None:
            gate.wait(timeout=3)
        for chunk in step.get("chunks", []):
            yield chunk
        if step.get("state") is not None:
            self.values = dict(step["state"])


def _trip_state():
    return {**_make_state(), "reply": "行程已生成。", "stage": "done"}


def _done_step(state=None):
    return {"chunks": [{"compose": {"stage": "compose"}}],
            "state": state if state is not None else _trip_state()}


@contextmanager
def api_with(tmp_path, graph, monkeypatch, **kw):
    monkeypatch.setattr(editing, "build_travel_matrix",
                        lambda points, mode="transit": _fake_matrix(points, mode))
    monkeypatch.setattr(editing, "_geometry_fetcher_cached", _fake_geom)
    svc = JobService(tmp_path / "tripick.db", graph_builder=lambda: graph, **kw)
    try:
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


def _post_msg(client, thread_id, message="行程", cid="m1"):
    return client.post(f"/api/threads/{thread_id}/messages",
                       json={"message": message, "client_msg_id": cid})


def _post_edit(client, thread_id, payload, cid="e1"):
    body = {"client_msg_id": cid, **payload}
    return client.post(f"/api/threads/{thread_id}/edits", json=body)


def _job(client, job_id):
    return client.get(f"/api/jobs/{job_id}").json()


def _wait_status(client, job_id, statuses=("done",), timeout=3.0):
    return _wait(lambda: (lambda v: v if v.get("status") in statuses else None)(_job(client, job_id)),
                 timeout=timeout)


def _spots(result, day_no):
    day = result["itinerary"]["days"][day_no - 1]
    return [it["poi_id"] for it in day["items"]
            if it.get("kind", "spot") == "spot" and it.get("segment") != "continue"]


def _ready_thread(client, thread_id="thread-edit-1"):
    job = _post_msg(client, thread_id).json()["job_id"]
    view = _wait_status(client, job)
    assert view["status"] == "done", view
    return view


# ---------------- 参数校验 / 404 / 409 ----------------

def test_edit_endpoints_validation_and_missing_thread(tmp_path, monkeypatch):
    graph = EditGraph(steps=[_done_step({"reply": "还没排行程", "stage": "done"})])
    with api_with(tmp_path, graph, monkeypatch) as (client, _):
        # 不存在的会话
        assert client.get("/api/threads/no-such/edit-options").status_code == 404
        r = _post_edit(client, "no-such", {"op": "lock", "poi_id": "A"})
        assert r.status_code == 404 and r.json()["detail"]["code"] == "thread_not_found"
        # 非法 id
        assert client.get("/api/threads/bad id!/edit-options").status_code == 422
        assert _post_edit(client, "bad id!", {"op": "lock"}).status_code == 422

        # 有会话但没有行程
        thread = "thread-empty"
        job = _post_msg(client, thread).json()["job_id"]
        _wait_status(client, job)
        r = client.get(f"/api/threads/{thread}/edit-options")
        assert r.status_code == 409 and r.json()["detail"]["code"] == "edit_no_trip"
        # 不支持的 op / 缺 client_msg_id
        r = _post_edit(client, thread, {"op": "explode"})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "edit_bad_op"
        r = client.post(f"/api/threads/{thread}/edits", json={"op": "lock", "poi_id": "A"})
        assert r.status_code == 422
        # 没有行程时合法 op 也走失败 job（中文 message），不污染会话
        r = _post_edit(client, thread, {"op": "remove", "poi_id": "A"}, cid="e-nolock")
        assert r.status_code == 202
        view = _wait_status(client, r.json()["job_id"], ("failed",))
        assert view["error"] == {"code": "edit_no_trip", "message": "还没有可调整的行程，先生成一版吧。"}
        assert view["result"] is None and view["stage"] == "edit"


def test_edit_thread_busy_returns_409(tmp_path, monkeypatch):
    gate = threading.Event()
    state = _trip_state()
    graph = EditGraph(steps=[{"gate": gate, "chunks": [{"parse": {"stage": "parse"}}],
                              "state": state}])
    with api_with(tmp_path, graph, monkeypatch) as (client, _):
        job = _post_msg(client, "thread-busy-edit").json()["job_id"]
        _wait_status(client, job, ("running",))
        r = _post_edit(client, "thread-busy-edit", {"op": "lock", "poi_id": "A"})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "thread_busy"
        gate.set()
        _wait_status(client, job)


# ---------------- 锁 / 删 / 解锁 / 幂等 / 快照 ----------------

def test_edit_lock_blocks_remove_then_unlock_and_remove_updates_snapshot(tmp_path, monkeypatch):
    graph = EditGraph(steps=[_done_step()])
    with api_with(tmp_path, graph, monkeypatch) as (client, _):
        _ready_thread(client, "thread-flow")
        assert graph.values["itinerary"]["days"]

        # 锁 B
        r = _post_edit(client, "thread-flow", {"op": "lock", "poi_id": "B"}, cid="lock-b")
        assert r.status_code == 202 and r.json()["status"] in ("pending", "running", "done")
        v = _wait_status(client, r.json()["job_id"])
        assert v["status"] == "done" and v["stage"] == "edit"
        assert v["result"]["reply"] == ""     # 编辑不播报“已锁定…”，结果由界面直接体现
        assert v["result"]["edit"]["locks"] == [{"poi_id": "B", "name": "B点", "day": 1}]
        assert _spots(v["result"], 1) == ["A", "B", "C"]      # 锁不改行程
        assert graph.updates[-1]["as_node"] == "compose"

        # 锁着不能删 → 失败 job，中文 message，不改行程
        r = _post_edit(client, "thread-flow", {"op": "remove", "poi_id": "B"}, cid="rm-b")
        v = _wait_status(client, r.json()["job_id"], ("failed",))
        assert v["error"] == {"code": "edit_locked", "message": "这个地点已锁定，先解锁再删除。"}
        assert v["result"] is None
        # 锁着不能移
        r = _post_edit(client, "thread-flow", {"op": "move", "poi_id": "B", "day": 2}, cid="mv-b")
        v = _wait_status(client, r.json()["job_id"], ("failed",))
        assert v["error"]["code"] == "edit_locked"

        # 解锁 → 删
        r = _post_edit(client, "thread-flow", {"op": "unlock", "poi_id": "B"}, cid="unlock-b")
        v = _wait_status(client, r.json()["job_id"])
        assert v["result"]["edit"]["locks"] == []
        r = _post_edit(client, "thread-flow", {"op": "remove", "poi_id": "B"}, cid="rm-b2")
        v = _wait_status(client, r.json()["job_id"])
        assert v["result"]["reply"] == ""
        assert _spots(v["result"], 1) == ["A", "C"]
        assert _spots(v["result"], 2) == ["D", "E"]
        assert v["result"]["edit"]["locks"] == []
        assert v["result"]["edit"]["manual_costs"].get("tickets") == {}
        assert v["result"]["itinerary"]["totals"]["spot_count"] == 4
        assert all(it["name"] != "B点"
                   for it in graph.values["itinerary"]["days"][0]["items"])

        # 同 client_msg_id 幂等：返回同一个 job，不重复执行
        before_updates = len(graph.updates)
        r1 = _post_edit(client, "thread-flow", {"op": "lock", "poi_id": "A"}, cid="dup-1")
        _wait_status(client, r1.json()["job_id"])
        r2 = _post_edit(client, "thread-flow", {"op": "lock", "poi_id": "A"}, cid="dup-1")
        assert r2.status_code == 202 and r2.json()["job_id"] == r1.json()["job_id"]
        time.sleep(0.05)
        assert len(graph.updates) == before_updates + 1


# ---------------- 预算手填 / 自定义酒店 ----------------

def test_edit_set_cost_and_set_hotel_through_api(tmp_path, monkeypatch):
    graph = EditGraph(steps=[_done_step()])

    def fake_hotel_search(city, keyword, limit=5):
        if keyword != "西湖边酒店":
            return []
        return [{"poi_id": "H1", "name": "西湖边酒店", "address": "南山路 1 号",
                 "category": "住宿服务:酒店", "district": "西湖区",
                 "lat": 30.245, "lng": 120.155}]

    monkeypatch.setattr(editing, "_search_hotel", fake_hotel_search)
    with api_with(tmp_path, graph, monkeypatch) as (client, _):
        _ready_thread(client, "thread-cost")

        r = _post_edit(client, "thread-cost",
                       {"op": "set_cost", "kind": "ticket", "poi_id": "D", "amount": 60}, cid="c1")
        v = _wait_status(client, r.json()["job_id"])
        ticket = next(i for i in v["result"]["budget"]["items"] if i["category"] == "门票")
        assert ticket["amount"] == 60 and "您已填写的" in ticket["note"]
        assert v["result"]["edit"]["manual_costs"] == {"tickets": {"D": 60}}

        r = _post_edit(client, "thread-cost",
                       {"op": "set_hotel", "name": "西湖边酒店", "amount": 700}, cid="c2")
        v = _wait_status(client, r.json()["job_id"])
        assert v["status"] == "done", v
        res = v["result"]
        assert res["itinerary"]["lodging"]["poi_id"] == "H1"
        assert res["itinerary"]["days"][0]["end_anchor"]["poi_id"] == "H1"
        assert res["itinerary"]["days"][1]["start_anchor"]["poi_id"] == "H1"
        lodging = next(i for i in res["budget"]["items"] if i["category"] == "住宿")
        assert lodging["amount"] == 700
        assert res["edit"]["manual_costs"] == {"tickets": {"D": 60}, "lodging": 700}
        assert any(x["poi_id"] == "H1" and x["lat"] == 30.245 for x in res["lodgings"])

        # edit-options 同步：候选只剩 F，手填值带回
        opts = client.get("/api/threads/thread-cost/edit-options").json()
        assert [c["poi_id"] for c in opts["candidates"]] == ["F"]
        assert opts["locks"] == []
        assert opts["manual_costs"] == {"tickets": {"D": 60}, "lodging": 700}

        # 查不到的酒店：失败 job 给中文提示，旧结果不变
        r = _post_edit(client, "thread-cost", {"op": "set_hotel", "name": "不存在酒店"}, cid="c3")
        v = _wait_status(client, r.json()["job_id"], ("failed",))
        assert v["error"]["code"] == "edit_hotel_not_found"
        assert "没在腾讯地图上核实到" in v["error"]["message"]
        assert graph.values["itinerary"]["lodging"]["poi_id"] == "H1"


# ---------------- 编辑可取消 ----------------

def test_edit_job_can_be_cancelled_while_running(tmp_path, monkeypatch):
    started = threading.Event()
    gate = threading.Event()
    graph = EditGraph(steps=[_done_step()])
    real_apply = editing.apply_edit

    def slow_apply(state, payload, **kw):
        started.set()
        gate.wait(timeout=3)
        return real_apply(state, payload, **kw)

    monkeypatch.setattr(editing, "apply_edit", slow_apply)
    with api_with(tmp_path, graph, monkeypatch) as (client, _):
        _ready_thread(client, "thread-cancel-edit")
        r = _post_edit(client, "thread-cancel-edit", {"op": "lock", "poi_id": "A"}, cid="c1")
        job = r.json()["job_id"]
        assert started.wait(timeout=3)
        c = client.post("/api/threads/thread-cancel-edit/cancel")
        assert c.status_code == 200 and c.json() == {"ok": True, "cancelled": 0, "cancelling": 1}
        gate.set()
        v = _wait_status(client, job, ("cancelled", "done", "failed"))
        assert v["status"] == "cancelled" and v["error"]["code"] == "cancelled"
        assert graph.updates == []            # 取消后不写回 checkpoint
        # 取消释放并发槽，可继续编辑
        r2 = _post_edit(client, "thread-cancel-edit", {"op": "lock", "poi_id": "A"}, cid="c2")
        v2 = _wait_status(client, r2.json()["job_id"])
        assert v2["status"] == "done"


# ---------------- 真实 LangGraph + SqliteSaver：锁点经编辑写回，换一批/太赶保留 ----------------

def test_lock_survives_edit_writeback_and_feedback_taisgan_regression(tmp_path, monkeypatch):
    """真实图全流程：生成 → 锁第 2 天的「大梅沙海滨公园」→ 编辑删掉第 1 天两个点写回 checkpoint
    → 用户说「太赶了」重选 → 重选后按经度均分本来会把大梅沙分到第 1 天，锁点仍须回到第 2 天。
    """
    from tests.test_agent_graph import NAMES, POI_IDS, FakeLLM, _picks, _setup_env

    future = time.strftime("%Y-%m-%d", time.localtime(time.time() + 10 * 86400))
    locked_name = NAMES[4]          # 大梅沙海滨公园：按经度均分原本在第 2 天
    removed_names = [NAMES[0], NAMES[1]]   # 删掉第 1 天两个点，剩下 6 个按经度均分成 3/3
    locked_pid = POI_IDS[locked_name]
    remaining = [n for n in NAMES if n != locked_name and n not in removed_names]
    fake_llm = FakeLLM(
        parse_queue=[{"city": "深圳", "days": 2, "start_date": future,
                      "budget_total": 2000, "party": "solo",
                      "interests": [], "must_go": []}],
        select_queue=[
            {"picks": _picks(list(NAMES)), "summary": "安排市区经典景点。"},
            {"picks": _picks([locked_name] + remaining), "summary": "少去两个点，节奏放慢。"},
        ],
    )
    _setup_env(monkeypatch, fake_llm)
    monkeypatch.setattr(editing, "build_travel_matrix",
                        lambda points, mode="transit": _fake_matrix(points, mode))
    monkeypatch.setattr(editing, "_geometry_fetcher_cached", _fake_geom)

    svc = JobService(tmp_path / "tripick.db")
    try:
        with TestClient(create_app(service=svc, frontend_dist=tmp_path / "no-dist")) as client:
            r1 = _post_msg(client, "thread-lock-real", message="周末去深圳，预算两千，一个人",
                           cid="r1")
            v1 = _wait_status(client, r1.json()["job_id"], ("done", "failed", "waiting_clarify"),
                              timeout=10)
            assert v1["status"] == "done", v1
            assert v1["result"]["itinerary"]["totals"]["spot_count"] == 8
            assert locked_pid in _spots(v1["result"], 2)

            # 锁「大梅沙海滨公园」（原第 2 天）
            r2 = _post_edit(client, "thread-lock-real",
                            {"op": "lock", "poi_id": locked_pid}, cid="e1")
            v2 = _wait_status(client, r2.json()["job_id"], timeout=10)
            assert v2["status"] == "done", v2
            assert v2["result"]["edit"]["locks"] == [
                {"poi_id": locked_pid, "name": locked_name, "day": 2}]

            # 删第 1 天两个点
            for i, name in enumerate(removed_names):
                r3 = _post_edit(client, "thread-lock-real",
                                {"op": "remove", "poi_id": POI_IDS[name]}, cid=f"e-rm-{i}")
                v3 = _wait_status(client, r3.json()["job_id"], timeout=10)
                assert v3["status"] == "done", v3
                assert v3["result"]["edit"]["locks"][0]["poi_id"] == locked_pid
            assert v3["result"]["itinerary"]["totals"]["spot_count"] == 6
            assert set(_spots(v3["result"], 1)) == {POI_IDS[NAMES[2]], POI_IDS[NAMES[3]]}
            assert _spots(v3["result"], 2)[0] in [POI_IDS[n] for n in NAMES[4:]]

            # 用户说「太赶了」→ 重选 6 个（锁点必须保留）→ 排程把锁点放回第 2 天
            r4 = _post_msg(client, "thread-lock-real", message="太赶了", cid="r2")
            v4 = _wait_status(client, r4.json()["job_id"], ("done", "failed"), timeout=10)
            assert v4["status"] == "done", v4
            assert v4["result"]["itinerary"]["totals"]["spot_count"] == 6
            day1_ids = _spots(v4["result"], 1)
            day2_ids = _spots(v4["result"], 2)
            # 不锁的话按经度均分 6 个是 3/3，大梅沙会落在第 1 天；锁在第 2 天必须拉回去
            assert locked_pid in day2_ids, (day1_ids, day2_ids)
            assert locked_pid not in day1_ids
            assert len(day1_ids) == 2 and len(day2_ids) == 4
            assert v4["result"]["edit"]["locks"][0]["poi_id"] == locked_pid
    finally:
        svc.close()
