import itertools
import re
from datetime import date, timedelta

import pytest
from langgraph.types import Command

from app.agent import llm, nodes, research
from app.agent.graph import new_memory_graph
from app.agent.kb_context import build_kb_context, knowledge_prompt_payload
from app.agent.prompts import get_prompt
from app.agent import selecting
from app.providers import tencent_map

NAMES = ["莲花山公园", "深圳湾公园", "世界之窗", "仙湖植物园",
         "大梅沙海滨公园", "梧桐山", "欢乐谷", "深圳博物馆"]
POI_IDS = {name: f"poi_{i}" for i, name in enumerate(NAMES, 1)}

FULL_CONSTRAINTS = {
    "city": "深圳", "days": 2, "start_date": "2026-12-19",
    "budget_total": 2000, "party": "solo", "interests": [], "must_go": [],
}


def _picks(names):
    return [
        {"poi_id": POI_IDS[n], "reason": "适合看城市风光", "evidence_ids": ["ev_0001"]}
        for n in names
    ]


def _compose_reply(prompt: str) -> str:
    days = re.search(r'"days": (\d+)', prompt).group(1)
    spots = re.search(r'"spot_count": (\d+)', prompt).group(1)
    est = re.search(r'"estimated_total": (\d+)', prompt).group(1)
    total = re.search(r'"budget_total": (\d+)', prompt).group(1)
    rem = re.search(r'"remaining_vs_budget": (-?\d+)', prompt).group(1)
    return (f"深圳排了 {days} 天共 {spots} 个景点，估算花费 {est} 元，预算 {total} 元还剩 {rem} 元；"
            f"门票和住宿未核实，未计入。")


class FakeLLM:
    """按提示词角色返回固定 JSON，并记录所有提示词。"""

    def __init__(self, parse_queue, select_queue, extract_names=None):
        self.prompts = []
        self.parse_queue = list(parse_queue)
        self.select_queue = list(select_queue)
        self.extract_names = list(extract_names or NAMES)

    def __call__(self, prompt, *, max_tokens=1500, temperature=0.1):
        self.prompts.append(prompt)
        if "槽位抽取器" in prompt:
            return {"constraints": self.parse_queue.pop(0), "assumptions": []}
        if "住宿证据整理员" in prompt:
            m = re.search(r"ev_\d{4}", prompt)
            items = []
            if m:
                items = [{"name": "深圳测试酒店", "area": "福田区", "price_range": "300 元起",
                          "summary": "近地铁", "evidence_ids": [m.group(0)]}]
            return {"items": items}
        if "证据整理员" in prompt:
            m = re.search(r"ev_\d{4}", prompt)
            ev = m.group(0) if m else "ev_0001"
            return {"items": [
                {"name": n, "summary": "适合看城市风光", "claim_type": "玩法", "evidence_ids": [ev]}
                for n in self.extract_names
            ]}
        if "行程选点顾问" in prompt:
            return self.select_queue.pop(0)
        if "行程管家" in prompt:
            return {"reply": _compose_reply(prompt)}
        raise AssertionError(f"未知提示词: {prompt[:40]}")


def _setup_env(monkeypatch, fake_llm: FakeLLM):
    counter = itertools.count(1)
    today = date.today().isoformat()

    def fake_web_search(query, count=5):
        i = next(counter)
        return [
            {"title": f"攻略{i}", "url": f"https://example.com/{i}",
             "snippet": f"{query} 的介绍与玩法", "media": "示例网",
             "publish_date": today, "refer": f"ref_{i}"},
            {"title": f"攻略B{i}", "url": f"https://example.com/b{i}",
             "snippet": f"{query} 更多玩法", "media": "示例网",
             "publish_date": today, "refer": f"ref_b{i}"},
        ]

    def fake_search_poi(city, keyword, limit=5):
        if keyword == "深圳测试酒店":
            return [{"poi_id": "poi_hotel", "name": "深圳测试酒店", "address": "福田区",
                     "category": "住宿服务:酒店", "district": "福田区",
                     "lat": 22.541, "lng": 114.051}]
        if keyword in POI_IDS:
            idx = NAMES.index(keyword)
            return [{"poi_id": POI_IDS[keyword], "name": keyword, "address": "深圳",
                     "category": "旅游景点:公园", "district": "福田区",
                     "lat": 22.54 + idx * 0.001, "lng": 114.05 + idx * 0.002}]
        return []

    def fake_weather(lat, lng, start_date, days):
        d0 = date.fromisoformat(start_date)
        return {
            (d0 + timedelta(days=i)).isoformat(): {
                "date": (d0 + timedelta(days=i)).isoformat(),
                "weather_code": 1, "text": "晴", "temp_min": 10, "temp_max": 18,
                "rain_prob": 20, "sunrise": "06:58", "sunset": "17:43",
            }
            for i in range(days)
        }

    monkeypatch.setattr(llm, "chat_json", fake_llm)
    monkeypatch.setattr(research, "web_search", fake_web_search)
    monkeypatch.setattr(research, "search_poi", fake_search_poi)
    monkeypatch.setattr(nodes, "fetch_daily_forecast", fake_weather)
    monkeypatch.setattr(nodes, "build_travel_matrix", lambda spots, mode="transit", **kw: {})


def _run_full_graph(monkeypatch, thread_id="t-full"):
    fake_llm = FakeLLM(
        parse_queue=[dict(FULL_CONSTRAINTS)],
        select_queue=[{"picks": _picks(NAMES), "summary": "安排市区经典景点。"}],
    )
    _setup_env(monkeypatch, fake_llm)
    g = new_memory_graph()
    config = {"configurable": {"thread_id": thread_id}}
    result = g.invoke(
        {"messages": [{"role": "user", "content": "周末去深圳，预算两千，一个人，想吃沙井蚝"}]},
        config,
    )
    return g, config, result, fake_llm


# ==================== 辅助函数 ====================

def test_build_kb_context_hits_term_and_holiday():
    c = {"city": "深圳", "start_date": "2026-12-31", "days": 3}
    kb = build_kb_context(c, "跨年去深圳，想吃沙井蚝")
    assert [t["term"] for t in kb["matched_terms"]] == ["沙井蚝"]
    assert [h["name"] for h in kb["holiday"]["holidays"]] == ["元旦"]
    payload = knowledge_prompt_payload(kb)
    assert payload["matched_terms"][0]["term"] == "沙井蚝"
    assert payload["holidays"][0]["name"] == "元旦"


def test_build_search_queries_includes_kb_term_and_holiday():
    c = {"city": "深圳", "days": 2, "party": "solo", "interests": [], "must_go": []}
    kb = {
        "matched_terms": [{"term": "沙井蚝", "category": "美食"}],
        "holiday": {"holidays": [{"name": "元旦"}], "school_breaks": []},
    }
    qs = research.build_search_queries(c, kb)
    assert any("深圳 沙井蚝 推荐" == q for q in qs)
    assert any("深圳 元旦 旅游 预约 人多" == q for q in qs)
    assert len(qs) <= research.MAX_SEARCH_QUERIES


def test_day_problem_and_solve_route():
    assert nodes._day_problem({"day": 1, "items": [1], "end_time": "23:40",
                               "total_travel_min": 10}) is not None
    assert nodes._day_problem({"day": 1, "items": [1], "end_time": "22:00",
                               "total_travel_min": 10}) is None
    assert nodes._day_problem({"day": 1, "items": [1], "end_time": "16:00",
                               "total_travel_min": 30}) is None
    assert "19:00" in (nodes._day_problem({"day": 1, "items": [], "unplaced": ["x"],
                                           "end_time": "18:00", "total_travel_min": 0}) or "")
    assert nodes.route_after_solve({"diagnostics": {"code": "x"}, "solve_retry_count": 0}) == "select"
    assert nodes.route_after_solve({"diagnostics": {"code": "x"}, "solve_retry_count": 2}) == "compose"
    assert nodes.route_after_solve({"diagnostics": None}) == "compose"


# ==================== 端到端（全 mock，不联网） ====================

def test_graph_full_flow(monkeypatch):
    g, config, result, fake_llm = _run_full_graph(monkeypatch)

    assert result["reply"]
    assert "深圳排了 2 天共 8 个景点" in result["reply"]
    assert "未核实" in result["reply"]
    assert len(result["itinerary"]["days"]) == 2
    assert result["itinerary"]["totals"]["spot_count"] == 8
    assert [t["term"] for t in result["kb"]["matched_terms"]] == ["沙井蚝"]
    assert any(q == "深圳 沙井蚝 推荐" for q in result["search_queries"])

    extract_prompts = [p for p in fake_llm.prompts if "证据整理员" in p and "住宿" not in p]
    assert extract_prompts and "沙井蚝" in extract_prompts[0]
    assert "evidence_ids" in extract_prompts[0] or "证据链" in extract_prompts[0]

    assert result["citations"]
    assert all(c["ev_id"].startswith("ev_") for c in result["citations"])
    assert all(c["url"].startswith("https://example.com/") for c in result["citations"])
    assert len(result["lodgings"]) == 1
    assert result["lodgings"][0]["name"] == "深圳测试酒店"
    # 多天行程：第 1 天景点→住宿，最后一天住宿→景点，不再首尾都回住宿
    d0, d1 = result["itinerary"]["days"]
    assert d0["start_anchor"] is None
    assert d0["end_anchor"]["name"] == "深圳测试酒店" and d0["return_leg"]
    assert d0["items"][0]["travel_mode"] is None
    assert d1["start_anchor"]["name"] == "深圳测试酒店"
    assert d1["end_anchor"] is None and d1["return_leg"] is None
    assert d1["items"][0]["travel_mode"] is not None
    assert "第 1 天先去景点" in result["itinerary"]["assumptions"][0]
    assert result["budget"]["items"][0]["amount"] == 240
    assert any(it["amount"] is None for it in result["budget"]["items"])


def test_graph_clarify_interrupt_and_resume(monkeypatch):
    future = date.today() + timedelta(days=10)
    future_iso = future.isoformat()
    future_cn = f"{future.month}月{future.day}日"
    fake_llm = FakeLLM(
        parse_queue=[
            {"city": "深圳", "days": 2},
            {"city": "深圳", "days": 2, "start_date": future_iso,
             "budget_total": 2000, "party": "solo"},
        ],
        select_queue=[{"picks": _picks(NAMES), "summary": "安排市区经典景点。"}],
    )
    _setup_env(monkeypatch, fake_llm)
    g = new_memory_graph()
    config = {"configurable": {"thread_id": "t-clarify"}}

    r1 = g.invoke(
        {"messages": [{"role": "user", "content": "周末去深圳，想吃沙井蚝"}]}, config
    )
    assert "__interrupt__" in r1
    payload = r1["__interrupt__"][0].value
    assert payload["round"] == 1
    fields = [q["field"] for q in payload["questions"]]
    assert fields == ["budget_total", "party"]

    r2 = g.invoke(Command(resume=f"{future_cn}出发，预算两千，一个人"), config)
    assert "__interrupt__" not in r2
    assert r2["reply"]
    assert "深圳排了 2 天共 8 个景点" in r2["reply"]
    assert r2["constraints"]["start_date"] == future_iso
    assert r2["constraints"]["budget_total"] == 2000
    assert r2["constraints"]["party"] == "solo"
    assert r2["clarify_round"] == 1
    assert [t["term"] for t in r2["kb"]["matched_terms"]] == ["沙井蚝"]


def test_graph_clarify_max_rounds_aborts_when_hard_missing(monkeypatch):
    fake_llm = FakeLLM(
        parse_queue=[{"city": "深圳", "days": 2}] * 3,
        select_queue=[],
    )
    monkeypatch.setattr(llm, "chat_json", fake_llm)
    g = new_memory_graph()
    config = {"configurable": {"thread_id": "t-abort"}}

    r1 = g.invoke({"messages": [{"role": "user", "content": "去深圳玩两天"}]}, config)
    assert "__interrupt__" in r1
    r2 = g.invoke(Command(resume="没想好日期"), config)
    assert "__interrupt__" in r2
    assert r2["__interrupt__"][0].value["round"] == 2
    r3 = g.invoke(Command(resume="还是没想好"), config)
    assert "__interrupt__" not in r3
    assert r3["error"] == "missing_after_clarify"
    assert "出发日期" in r3["reply"]
    assert r3["constraints"]["party"] == "unknown"
    assert "未设预算上限" in "".join(r3["assumptions"])


def test_graph_feedback_reselects_and_excludes(monkeypatch):
    first_picks = list(NAMES)
    second_picks = [n for n in NAMES if n != "欢乐谷"]
    fake_llm = FakeLLM(
        parse_queue=[dict(FULL_CONSTRAINTS)],
        select_queue=[
            {"picks": _picks(first_picks), "summary": "安排市区经典景点。"},
            {"picks": _picks(second_picks), "summary": "少去一个点，节奏放慢。"},
        ],
    )
    _setup_env(monkeypatch, fake_llm)
    g = new_memory_graph()
    config = {"configurable": {"thread_id": "t-feedback"}}

    r1 = g.invoke(
        {"messages": [{"role": "user", "content": "周末去深圳，预算两千，一个人"}]}, config
    )
    assert r1["itinerary"]["totals"]["spot_count"] == 8
    assert "欢乐谷" in [it["name"] for d in r1["itinerary"]["days"] for it in d["items"]]

    r2 = g.invoke(
        {"messages": [{"role": "user", "content": "太赶了，不想去欢乐谷"}]}, config
    )
    assert r2["reselect_count"] == 1
    assert "poi_7" in r2["excluded_pois"]
    assert r2["feedback"] is None
    assert r2["itinerary"]["totals"]["spot_count"] == 7
    names = [it["name"] for d in r2["itinerary"]["days"] for it in d["items"]]
    assert "欢乐谷" not in names
    assert "深圳排了 2 天共 7 个景点" in r2["reply"]

    select_prompts = [p for p in fake_llm.prompts if "行程选点顾问" in p]
    assert len(select_prompts) == 2
    assert "要重新选点）：null" in select_prompts[0]
    assert "太赶了，不想去欢乐谷" in select_prompts[1]


def test_feedback_third_round_shows_limit_notice(monkeypatch):
    fake_llm = FakeLLM(
        parse_queue=[dict(FULL_CONSTRAINTS)],
        select_queue=[
            {"picks": _picks(NAMES), "summary": "安排市区经典景点。"},
            {"picks": _picks(NAMES[:7]), "summary": "少去一个点，节奏放慢。"},
            {"picks": _picks(NAMES[:6]), "summary": "再去掉一个点。"},
        ],
    )
    _setup_env(monkeypatch, fake_llm)
    g = new_memory_graph()
    config = {"configurable": {"thread_id": "t-feedback-limit"}}

    r1 = g.invoke(
        {"messages": [{"role": "user", "content": "周末去深圳，预算两千，一个人"}]}, config
    )
    assert r1["itinerary"]["totals"]["spot_count"] == 8

    r2 = g.invoke({"messages": [{"role": "user", "content": "太赶了"}]}, config)
    assert r2["reselect_count"] == 1 and r2["itinerary"]["totals"]["spot_count"] == 7

    r3 = g.invoke({"messages": [{"role": "user", "content": "还是太赶了"}]}, config)
    assert r3["reselect_count"] == 2 and r3["itinerary"]["totals"]["spot_count"] == 6

    prompts_before = len(fake_llm.prompts)
    r4 = g.invoke({"messages": [{"role": "user", "content": "还是太赶了"}]}, config)
    assert "2 次" in (r4.get("notice") or "")
    assert len(fake_llm.prompts) == prompts_before
    assert r4["itinerary"]["totals"]["spot_count"] == 6


def test_feedback_reselect_limit_notice():
    out = nodes.node_feedback({
        "reselect_count": 2,
        "messages": [{"role": "user", "content": "换一批"}],
        "selected": {},
        "constraints": {},
        "candidates": [],
    })
    assert out["notice"] and "2 次" in out["notice"]
    merged = {**out}
    merged["messages"] = [{"role": "user", "content": "换一批"}]
    assert nodes.route_after_feedback(merged) == "end"


def test_solve_multiday_first_last_open_middle_closed(monkeypatch):
    spots = [
        {"poi_id": f"poi_{i}", "name": f"景点{i}", "verified": True,
         "lng": 114.05 + i * 0.01, "lat": 22.54, "category": "公园"}
        for i in range(1, 7)
    ]
    state = {
        "constraints": {"city": "深圳", "days": 3, "start_date": "2026-12-19"},
        "selected": {"picks": [{"poi_id": f"poi_{i}", "reason": "适合看城市风光",
                                "evidence_ids": ["ev_0001"]} for i in range(1, 7)]},
        "candidates": spots,
        "lodgings": [{"poi_id": "hotel_1", "name": "深圳测试酒店", "address": "福田区",
                      "verified": True, "lng": 114.06, "lat": 22.54}],
    }
    monkeypatch.setattr(nodes, "build_travel_matrix", lambda pts, mode="transit", **kw: {})

    out = nodes.node_solve(state)

    days = out["itinerary"]["days"]
    assert out["diagnostics"] is None and len(days) == 3
    assert days[0]["start_anchor"] is None and days[0]["end_anchor"]["name"] == "深圳测试酒店"
    assert days[0]["return_leg"] and days[0]["items"][0]["travel_mode"] is None
    assert days[1]["start_anchor"]["name"] == "深圳测试酒店"
    assert days[1]["end_anchor"]["name"] == "深圳测试酒店" and days[1]["return_leg"]
    assert days[1]["items"][0]["travel_mode"] is not None
    assert days[2]["start_anchor"]["name"] == "深圳测试酒店"
    assert days[2]["end_anchor"] is None and days[2]["return_leg"] is None


def test_solve_builds_route_matrix_per_day(monkeypatch):
    """#3：矩阵按天分组（当天景点 + 当天用到的住宿），不再全景点两两组合。"""
    spots = [
        {"poi_id": f"poi_{i}", "name": f"景点{i}", "verified": True,
         "lng": 114.05 + i * 0.01, "lat": 22.54, "category": "公园"}
        for i in range(1, 7)
    ]
    state = {
        "constraints": {"city": "深圳", "days": 3, "start_date": "2026-12-19"},
        "selected": {"picks": [{"poi_id": f"poi_{i}", "reason": "适合看城市风光",
                                "evidence_ids": ["ev_0001"]} for i in range(1, 7)]},
        "candidates": spots,
        "lodgings": [{"poi_id": "hotel_1", "name": "深圳测试酒店", "address": "福田区",
                      "verified": True, "lng": 114.06, "lat": 22.54}],
    }
    calls = []

    def fake_matrix(points, mode="transit", **kw):
        calls.append(sorted(p["poi_id"] for p in points))
        assert "deadline" in kw
        return {}

    monkeypatch.setattr(nodes, "build_travel_matrix", fake_matrix)
    monkeypatch.setattr(nodes, "build_itinerary_map",
                        lambda itinerary, **kw: {"status": "unavailable"})

    out = nodes.node_solve(state)
    assert out["diagnostics"] is None
    assert len(calls) == 3
    assert all(len(c) <= 3 for c in calls)                 # 每天 2 个景点 + 住宿
    assert any("hotel_1" in c for c in calls)
    assert all(not ({"poi_1", "poi_6"} <= set(c)) for c in calls)  # 跨天不再同算


def test_solve_attaches_real_directed_geometry_to_the_final_itinerary(monkeypatch):
    spots = [
        {"poi_id": f"poi_{i}", "name": f"景点{i}", "verified": True,
         "lng": 114.05 + i * 0.01, "lat": 22.54, "category": "公园"}
        for i in range(1, 5)
    ]
    state = {
        "constraints": {"city": "深圳", "days": 2, "start_date": "2026-12-19"},
        "selected": {"picks": [{"poi_id": f"poi_{i}", "reason": "适合看城市风光",
                                "evidence_ids": ["ev_0001"]} for i in range(1, 5)]},
        "candidates": spots,
        "lodgings": [{"poi_id": "hotel_1", "name": "深圳测试酒店", "address": "福田区",
                      "verified": True, "lng": 114.06, "lat": 22.54}],
    }

    def fake_matrix(points, mode="transit", **kw):
        return {
            (a["poi_id"], b["poi_id"]): {
                "mode": "walk", "distance_km": 1.0, "duration_min": 12,
                "source": "tencent", "estimated": False,
            }
            for a in points for b in points if a["poi_id"] != b["poi_id"]
        }

    calls = []

    def fake_geometry(mode, from_point, to_point):
        calls.append((mode, from_point["lat"], from_point["lng"], to_point["lat"], to_point["lng"]))
        return {
            "mode": mode, "duration_min": 12, "distance_km": 1.0, "source": "tencent",
            "polyline": [[from_point["lat"], from_point["lng"]], [to_point["lat"], to_point["lng"]]],
        }

    monkeypatch.setattr(nodes, "build_travel_matrix", fake_matrix)
    monkeypatch.setattr(tencent_map, "fetch_route_geometry", fake_geometry)

    out = nodes.node_solve(state)
    itinerary = out["itinerary"]
    map_data = itinerary["map"]

    assert map_data["status"] == "ready" and map_data["coordinate_system"] == "gcj-02"
    assert calls and len(map_data["legs"]) == len(calls)
    assert {leg["kind"] for leg in map_data["legs"]} == {"start", "between", "return"}
    assert all(leg["source"] == "tencent" and len(leg["polyline"]) == 2 for leg in map_data["legs"])
    assert all("深圳测试酒店" not in place["name"] for place in map_data["places"])
    # 住宿只在地图数据里脱敏，原行程的锚点名称仍用于个人结果展示。
    assert itinerary["days"][0]["return_leg"] and itinerary["days"][1]["start_anchor"]["name"] == "深圳测试酒店"


def test_graph_covered_city_uses_kb_spots_and_attributes(monkeypatch):
    spots = [
        {"name": "莲花山公园", "aliases": [], "category": "公园",
         "activities": ["登顶看城市风光"], "tags": ["日落", "出片"], "best_for": ["solo", "friends"]},
        {"name": "深圳湾公园", "aliases": [], "category": "公园",
         "activities": ["海边散步", "骑行"], "tags": ["海景"], "best_for": ["couple"]},
        {"name": "世界之窗", "aliases": [], "category": "风景名胜",
         "activities": ["微缩景观"], "tags": ["亲子"], "best_for": ["family_kids"]},
    ]
    fake_llm = FakeLLM(
        parse_queue=[dict(FULL_CONSTRAINTS)],
        select_queue=[{"picks": _picks(["莲花山公园", "深圳湾公园", "世界之窗"]),
                       "summary": "按属性选的三处。"}],
    )
    _setup_env(monkeypatch, fake_llm)
    monkeypatch.setattr(
        nodes, "build_kb_context",
        lambda c, user_text="": {"city": "深圳", "matched_terms": [], "holiday": {}, "spots": spots},
    )
    g = new_memory_graph()
    config = {"configurable": {"thread_id": "t-kb-spots"}}
    result = g.invoke(
        {"messages": [{"role": "user", "content": "周末去深圳，预算两千，一个人"}]}, config
    )

    assert result["itinerary"]["totals"]["spot_count"] == 3
    verified = {c["name"]: c for c in result["candidates"] if c.get("verified")}
    assert set(verified) == {"莲花山公园", "深圳湾公园", "世界之窗"}
    assert verified["莲花山公园"]["tags"] == ["日落", "出片"]
    assert verified["莲花山公园"]["best_for"] == ["solo", "friends"]
    assert not any("可游玩的地点" in p for p in fake_llm.prompts)
    assert sorted(result["search_queries"]) == sorted(
        ["深圳 莲花山公园", "深圳 深圳湾公园", "深圳 世界之窗"]
    )
    select_prompts = [p for p in fake_llm.prompts if "行程选点顾问" in p]
    assert select_prompts and "best_for" in select_prompts[0] and "户外" not in select_prompts[0]


def test_day_problem_23_00_boundary_and_message():
    assert nodes._day_problem({"day": 1, "items": [{"kind": "spot"}], "end_time": "23:00",
                               "total_travel_min": 10}) is None
    msg = nodes._day_problem({"day": 1, "items": [{"kind": "spot"}], "end_time": "23:10",
                              "total_travel_min": 10})
    assert msg and "23:10" in msg and "23:00" in msg


def test_build_day_late_end_flags_day_problem():
    from app.solver.route import build_day

    day = build_day([{"poi_id": "p1", "name": "公园A", "lng": 114.05, "lat": 22.54,
                      "category": "公园", "reason": "", "evidence_ids": []}], start_time="22:00")
    assert day["end_time"] == "23:30"
    msg = nodes._day_problem({"day": 1, **day})
    assert msg and "23:00" in msg


def test_select_shortfall_recorded_and_compose_warns(monkeypatch):
    c = {"city": "深圳", "days": 2, "start_date": "2026-12-19", "budget_total": 2000,
         "party": "solo", "pace": "normal", "interests": [], "must_go": []}
    cands = [
        {"poi_id": f"p{i}", "name": f"点{i}", "category": "公园", "verified": True,
         "lat": 22.5 + i * 0.001, "lng": 114.0 + i * 0.01,
         "tags": [], "activities": [], "best_for": [], "evidence_ids": ["ev_0001"]}
        for i in range(3)
    ]

    def fake_request(prompt, pool, ev, c, target):
        return {"picks": [{"poi_id": p["poi_id"], "reason": "顺路可逛适合安排",
                           "evidence_ids": ["ev_0001"]} for p in pool[:target]],
                "summary": "按现有候选排了行程。"}

    ev = {"ev_id": "ev_0001", "title": "t", "url": "https://example.com/a",
          "snippet": "s", "source_type": "web", "publish_date": "2026-12-01",
          "fetched_at": "2026-12-19", "is_stale": False}
    monkeypatch.setattr(nodes.selecting, "request_selection", fake_request)
    out = nodes.node_select({"constraints": c, "candidates": cands,
                             "evidence": [ev], "assumptions": []})
    assert out["selected"]["pick_target"] == 3 and out["selected"]["shortfall"] == 5

    monkeypatch.setattr(nodes, "fetch_daily_forecast", lambda *a, **k: {})
    monkeypatch.setattr(nodes.llm, "chat_json",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down")))
    day = {"day": 1, "date": "2026-12-19", "start_time": "09:30", "end_time": "11:00",
           "total_travel_min": 0, "total_km": 0.0, "unplaced": [], "start_anchor": None,
           "end_anchor": None, "return_leg": None,
           "items": [{"kind": "spot", "poi_id": "p0", "name": "点0", "arrive": "09:30",
                      "leave": "11:00", "stay_min": 90, "travel_mode": None,
                      "travel_min": None, "travel_km": None, "reason": "",
                      "evidence_ids": ["ev_0001"]}]}
    state = {
        "constraints": c, "assumptions": [], "selected": out["selected"],
        "candidates": cands, "evidence": [ev],
        "itinerary": {"days": [day],
                      "totals": {"spot_count": 1, "total_travel_min": 0, "total_km": 0.0},
                      "assumptions": []},
        "kb": {}, "lodgings": [], "diagnostics": None, "weather": None,
    }
    composed = nodes.node_compose(state)
    assert any("候选景点只有 3 个可用" in w and "8 个" in w and "5 个" in w
               for w in composed["warnings"])


def test_validate_selection_summary_max_50():
    pool = [{"poi_id": "p1", "name": "A", "evidence_ids": ["ev_0001"]}]
    base = {"picks": [{"poi_id": "p1", "reason": "顺路可逛适合安排",
                       "evidence_ids": ["ev_0001"]}]}
    selecting.validate_selection({**base, "summary": "字" * 50}, pool,
                                 [{"ev_id": "ev_0001"}], {}, 1)
    with pytest.raises(AssertionError):
        selecting.validate_selection({**base, "summary": "字" * 51}, pool,
                                     [{"ev_id": "ev_0001"}], {}, 1)


def _compose_diag_state():
    c = {"city": "北京", "days": 1, "start_date": "2026-12-25", "budget_total": 1000,
         "party": "solo", "pace": "normal", "interests": [], "must_go": []}
    cands = [{"poi_id": "p0", "name": "故宫博物院", "category": "博物馆", "verified": True,
              "lat": 39.916, "lng": 116.397, "tags": [], "activities": [],
              "best_for": [], "evidence_ids": ["ev_0001"]}]
    day = {"day": 1, "date": "2026-12-25", "start_time": "09:30", "end_time": "12:00",
           "total_travel_min": 0, "total_km": 0.0, "unplaced": [], "start_anchor": None,
           "end_anchor": None, "return_leg": None,
           "items": [{"kind": "spot", "poi_id": "p0", "name": "故宫博物院",
                      "arrive": "09:30", "leave": "12:00", "stay_min": 150,
                      "travel_mode": None, "travel_min": None, "travel_km": None,
                      "reason": "", "evidence_ids": ["ev_0001"]}]}
    return {
        "constraints": c, "assumptions": [],
        "selected": {"picks": [{"poi_id": "p0", "reason": "适合", "evidence_ids": ["ev_0001"]}],
                     "summary": "x", "pick_target": 1, "shortfall": 0},
        "candidates": cands,
        "evidence": [{"ev_id": "ev_0001", "title": "t", "url": "https://example.com/a",
                      "snippet": "s", "source_type": "web", "publish_date": "2026-12-01",
                      "fetched_at": "2026-12-20", "is_stale": False}],
        "itinerary": {"days": [day],
                      "totals": {"spot_count": 1, "total_travel_min": 0, "total_km": 0.0},
                      "assumptions": []},
        "kb": {}, "lodgings": [], "weather": None,
        "diagnostics": {"code": "day_overpacked",
                        "message": "第 1 天路上要 265 分钟，太赶（超过 180 分钟）",
                        "suggestions": ["少选 1 个景点，或换成更顺路的点", "稍后再去，把太远的点放到另一天"]},
    }


def _stub_compose_budget(monkeypatch):
    monkeypatch.setattr(nodes, "build_budget", lambda *a, **k: {
        "budget_total": 1000,
        "estimated_total": 120,
        "remaining_vs_budget": 880,
        "over_budget": False,
        "currency": "CNY",
        "items": [{"category": "餐饮", "amount": 120}, {"category": "门票", "amount": None}],
        "warnings": [],
    })


def test_compose_accepts_feasible_reply_and_ignores_stale_diagnostics(monkeypatch):
    state = _compose_diag_state()
    feasible = "给你排了北京 1 天的行程，估算花费约 120 元，还剩 880 元；门票和住宿未核实，未计入。"
    monkeypatch.setattr(nodes, "fetch_daily_forecast", lambda *a, **k: {})
    _stub_compose_budget(monkeypatch)
    monkeypatch.setattr(nodes.llm, "chat_json", lambda *a, **k: {"reply": feasible})
    out = nodes.node_compose(state)
    assert out["reply"] == feasible
    assert "太赶" not in out["reply"] and "少选 1 个景点" not in out["reply"]
    # 诊断仍留给图路由/重试，不在成稿这一步被抹掉。
    assert state["diagnostics"]["code"] == "day_overpacked"


def test_compose_fallback_uses_itinerary_summary_not_diagnostics(monkeypatch):
    state = _compose_diag_state()
    monkeypatch.setattr(nodes, "fetch_daily_forecast", lambda *a, **k: {})
    _stub_compose_budget(monkeypatch)

    def _broken_llm(*a, **k):
        raise ValueError("模型输出不可用")

    monkeypatch.setattr(nodes.llm, "chat_json", _broken_llm)
    out = nodes.node_compose(state)
    assert out["reply"] == (
        "北京排了 1 天共 1 个景点，估算花费 120 元，按预算 1000 元还剩 880 元；"
        "门票和住宿未核实未计入。"
    )
    assert all(w not in out["reply"] for w in ("太赶", "少选 1 个景点", "可以考虑"))


def test_validate_reply_uses_only_itinerary_numbers():
    c = {"city": "北京", "days": 1, "budget_total": 1000}
    payload = {"days": 1, "spot_count": 1,
               "budget": {"budget_total": 1000, "estimated_total": 120, "remaining_vs_budget": 880}}
    budget = {"items": [{"amount": 120}, {"amount": None}]}
    good = "给你排了北京 1 天的行程，估算花费约 120 元，还剩 880 元；门票和住宿未核实，未计入。"
    assert nodes._validate_reply({"reply": good}, c, [], payload, budget) == good
    stale = "第 1 天路上要 265 分钟，太赶（超过 180 分钟）。可以考虑少选 1 个景点。门票和住宿未核实，未计入。"
    with pytest.raises(AssertionError):
        nodes._validate_reply({"reply": stale}, c, [], payload, budget)


def test_compose_prompt_no_longer_accepts_diagnostics():
    prompt = get_prompt("COMPOSE_PROMPT")
    assert "diagnostics_json" not in prompt
    assert "把已经排好的行程" in prompt


def test_day_problem_detects_cross_midnight_end():
    day = {"day": 1, "start_time": "09:30", "end_time": "01:55",
           "items": [{"kind": "spot"}], "total_travel_min": 10}
    msg = nodes._day_problem(day)
    assert msg and "23:00" in msg and "次日 01:55" in msg
    assert nodes._day_problem({**day, "end_time": "23:00"}) is None
    assert nodes._day_problem({**day, "end_time": "00:10"}) is not None


def test_build_day_cross_midnight_end_flags_day_problem():
    from app.solver.route import build_day

    day = build_day([{"poi_id": "p1", "name": "公园A", "lng": 114.05, "lat": 22.54,
                      "category": "公园", "reason": "", "evidence_ids": []}], start_time="22:50")
    assert day["end_time"] == "00:20"
    msg = nodes._day_problem({"day": 1, **day})
    assert msg and "次日 00:20" in msg and "23:00" in msg


def _diag_select_state(n_pool, diagnostics, retry_count, must_go=None):
    c = {"city": "北京", "days": 1, "start_date": "2026-12-25", "party": "solo",
         "pace": "normal", "budget_total": 1000, "interests": [], "must_go": must_go or []}
    cands = [{"poi_id": f"p{i}", "name": f"点{i}", "category": "公园", "verified": True,
              "lat": 39.9 + i * 0.001, "lng": 116.4 + i * 0.001,
              "tags": [], "activities": [], "best_for": [], "evidence_ids": ["ev_0001"]}
             for i in range(n_pool)]
    ev = {"ev_id": "ev_0001", "title": "t", "url": "https://example.com/a", "snippet": "s",
          "source_type": "web", "publish_date": "2026-12-01",
          "fetched_at": "2026-12-20", "is_stale": False}
    return {"constraints": c, "candidates": cands, "evidence": [ev], "assumptions": [],
            "diagnostics": diagnostics, "solve_retry_count": retry_count, "feedback": None}


def test_select_reduces_target_each_diagnostics_retry(monkeypatch):
    seen = []

    def fake_request(prompt, pool, ev, c, target):
        seen.append(target)
        return {"picks": [{"poi_id": p["poi_id"], "reason": "顺路可逛适合安排",
                           "evidence_ids": ["ev_0001"]} for p in pool[:target]],
                "summary": "按诊断少选一个点。"}

    monkeypatch.setattr(nodes.selecting, "request_selection", fake_request)
    diag = {"code": "day_overpacked", "message": "太赶", "suggestions": []}
    out0 = nodes.node_select(_diag_select_state(8, None, 0))
    assert seen[-1] == 4 and out0["selected"]["pick_target"] == 4
    out1 = nodes.node_select(_diag_select_state(8, diag, 0))
    assert seen[-1] == 3 and out1["selected"]["pick_target"] == 3
    assert out1["solve_retry_count"] == 1
    out2 = nodes.node_select(_diag_select_state(8, diag, 1))
    assert seen[-1] == 2 and out2["selected"]["pick_target"] == 2
    assert out2["solve_retry_count"] == 2


def test_select_target_floor_with_must_go_and_override(monkeypatch):
    seen = []

    def fake_request(prompt, pool, ev, c, target):
        seen.append(target)
        return {"picks": [{"poi_id": p["poi_id"], "reason": "顺路可逛适合安排",
                           "evidence_ids": ["ev_0001"]} for p in pool[:target]],
                "summary": "按诊断少选一个点。"}

    monkeypatch.setattr(nodes.selecting, "request_selection", fake_request)
    diag = {"code": "day_overpacked", "message": "太赶", "suggestions": []}
    out = nodes.node_select(_diag_select_state(8, diag, 1, must_go=["点0", "点1", "点2"]))
    assert seen[-1] == 3 and out["selected"]["pick_target"] == 3
    st = _diag_select_state(8, diag, 0)
    st["pick_target_override"] = 1
    out2 = nodes.node_select(st)
    assert seen[-1] == 1 and out2["selected"]["pick_target"] == 1


def test_build_search_queries_plain_keeps_skeleton():
    c = {"city": "深圳", "days": 2, "party": "solo", "interests": [], "must_go": []}
    qs = research.build_search_queries(c, {"matched_terms": [], "holiday": {}})
    assert qs == ["深圳 必去景点 推荐", "深圳 热门景点 排名",
                  "深圳 景点 推荐", "深圳 2天 行程 攻略 一个人"]


def test_build_search_queries_order_and_cap():
    c = {"city": "深圳", "days": 2, "party": "family_kids", "interests": ["海景"],
         "must_go": ["世界之窗"]}
    kb = {"matched_terms": [{"term": "沙井蚝"}, {"term": "海鲜"}],
          "holiday": {"holidays": [{"name": "元旦"}], "school_breaks": []}}
    qs = research.build_search_queries(c, kb)
    assert qs[:4] == ["深圳 必去景点 推荐", "深圳 热门景点 排名",
                      "深圳 景点 推荐 海景", "深圳 2天 行程 攻略 带娃"]
    assert "世界之窗 开放时间 预约 深圳" in qs
    assert "深圳 沙井蚝 推荐" in qs and "深圳 海鲜 推荐" not in qs
    assert "深圳 元旦 旅游 预约 人多" in qs
    assert len(qs) == research.MAX_SEARCH_QUERIES == 7


def test_feedback_mentions_alias_and_keeps_excluded_across_swap():
    cands = [
        {"poi_id": "poi_west", "name": "杭州西湖风景名胜区-花港观鱼", "aliases": ["西湖"]},
        {"poi_id": "poi_song", "name": "杭州宋城", "aliases": []},
        {"poi_id": "poi_ling", "name": "灵隐寺", "aliases": []},
        {"poi_id": "poi_dq", "name": "断桥残雪", "aliases": ["断桥"]},
    ]
    base = {
        "constraints": {"city": "杭州", "days": 1, "party": "couple", "must_go": ["西湖"]},
        "candidates": cands,
        "excluded_pois": [],
        "reselect_count": 0,
        "selected": {"picks": [{"poi_id": "poi_west", "reason": "西湖边散步看景"},
                               {"poi_id": "poi_song", "reason": "看演出"}],
                     "pick_target": 2},
    }
    r1 = nodes.node_feedback({
        **base,
        "messages": [{"role": "user", "content": "不想去西湖"}],
    })
    assert r1["excluded_pois"] == ["poi_west"]
    assert r1["constraints"]["must_go"] == []          # 被排除的必去项也移除

    r2 = nodes.node_feedback({
        **base,
        "messages": [{"role": "user", "content": "换一批"}],
        "excluded_pois": r1["excluded_pois"],
        "reselect_count": 1,
        "selected": {"picks": [{"poi_id": "poi_ling", "reason": "逛古寺"},
                               {"poi_id": "poi_dq", "reason": "断桥看湖"}],
                     "pick_target": 2},
    })
    assert set(r2["excluded_pois"]) == {"poi_west", "poi_ling", "poi_dq"}
    assert r2["reselect_count"] == 2


def test_feedback_mentions_city_prefixed_and_compound_names():
    cands = [
        {"poi_id": "poi_szw", "name": "深圳世界之窗", "aliases": []},
        {"poi_id": "poi_hgg", "name": "深圳欢乐谷-追风者", "aliases": []},
    ]
    base = {"constraints": {"city": "深圳", "days": 1, "party": "solo"}, "candidates": cands,
            "excluded_pois": [], "reselect_count": 0,
            "selected": {"picks": [{"poi_id": "poi_szw", "reason": "微缩景观"},
                                   {"poi_id": "poi_hgg", "reason": "过山车"}],
                         "pick_target": 2}}
    r = nodes.node_feedback({
        **base,
        "messages": [{"role": "user", "content": "不想去世界之窗，也不想去追风者"}],
    })
    assert set(r["excluded_pois"]) == {"poi_szw", "poi_hgg"}


def test_sqlite_saver_persists_clarify_across_reconnects(tmp_path, monkeypatch):
    """模拟服务重启：关闭 SQLite 连接后重新建图，仍能从追问中断处继续。"""
    import sqlite3

    from langgraph.checkpoint.sqlite import SqliteSaver

    from app.agent.graph import build_graph

    future = date.today() + timedelta(days=10)
    future_iso = future.isoformat()
    future_cn = f"{future.month}月{future.day}日"
    fake_llm = FakeLLM(
        parse_queue=[
            {"city": "深圳", "days": 2},
            {"city": "深圳", "days": 2, "start_date": future_iso,
             "budget_total": 2000, "party": "solo"},
        ],
        select_queue=[{"picks": _picks(NAMES), "summary": "安排市区经典景点。"}],
    )
    _setup_env(monkeypatch, fake_llm)
    db_path = tmp_path / "graph.db"
    cfg = {"configurable": {"thread_id": "t-sqlite-persist"}}

    conn1 = sqlite3.connect(str(db_path), check_same_thread=False)
    try:
        saver1 = SqliteSaver(conn1)
        saver1.setup()
        g1 = build_graph(saver1)
        r1 = g1.invoke(
            {"messages": [{"role": "user", "content": "周末去深圳，想吃沙井蚝"}]}, cfg
        )
        assert "__interrupt__" in r1
    finally:
        conn1.close()

    conn2 = sqlite3.connect(str(db_path), check_same_thread=False)
    try:
        saver2 = SqliteSaver(conn2)
        saver2.setup()
        g2 = build_graph(saver2)
        snapshot = g2.get_state(cfg)
        assert snapshot.interrupts
        r2 = g2.invoke(Command(resume=f"{future_cn}出发，预算两千，一个人"), cfg)
        assert "__interrupt__" not in r2 and r2.get("reply")
        assert r2["constraints"]["start_date"] == future_iso
    finally:
        conn2.close()
