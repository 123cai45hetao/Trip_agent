import builtins
import json
from types import SimpleNamespace

import pytest

import flow_compose
import flow_parse
import flow_research
import flow_route
import flow_select


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _fake_client(content: str):
    def create(**kwargs):
        return SimpleNamespace(
            choices=[SimpleNamespace(
                message=SimpleNamespace(content=content),
                finish_reason="stop",
            )]
        )

    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


# ==================== flow_parse ====================

def test_flow_parse_main_asks_missing_and_finishes(monkeypatch, capsys):
    answers = iter(["周末去深圳", "预算两千，一个人"])
    monkeypatch.setattr(builtins, "input", lambda prompt="": next(answers))

    calls = []

    def fake_parse(text, prev):
        calls.append((text, dict(prev)))
        if len(calls) == 1:
            return {
                "constraints": {"city": "深圳", "days": 2, "start_date": "2026-12-19"},
                "assumptions": ["把“周末”理解为 2026-12-19 周六出发、玩两天"],
            }
        return {"constraints": {"budget_total": 2000, "party": "solo"}, "assumptions": []}

    monkeypatch.setattr(flow_parse, "parse_once", fake_parse)

    flow_parse.main()
    out = capsys.readouterr().out

    assert calls[0][0] == "周末去深圳" and calls[1][0] == "预算两千，一个人"
    assert calls[1][1]["city"] == "深圳"
    assert "还差几项" in out
    assert "总预算大概多少" in out
    assert "还是和谁一起" in out
    assert "条件齐了" in out
    assert '"city": "深圳"' in out
    assert '"budget_total": 2000' in out
    assert '"party": "solo"' in out


# ==================== flow_route ====================

def _route_fixture():
    candidates = []
    picks = []
    for i in range(1, 5):
        poi_id = f"p{i}"
        candidates.append({
            "poi_id": poi_id, "name": f"景点{i}", "verified": True,
            "lng": 114.00 + i * 0.01, "lat": 22.54,
            "category": "公园" if i % 2 else "风景名胜", "evidence_ids": ["ev_0001"],
        })
        picks.append({
            "poi_id": poi_id, "reason": "适合看城市风光", "evidence_ids": ["ev_0001"],
        })
    research = {
        "constraints": {"city": "深圳", "days": 2, "start_date": "2026-12-19"},
        "evidence": [{"ev_id": "ev_0001"}],
        "candidates": candidates,
        "lodgings": [],
    }
    select = {
        "constraints": {"city": "深圳", "days": 2, "start_date": "2026-12-19"},
        "assumptions": [],
        "picks": picks,
        "summary": "样例",
    }
    return research, select


def test_flow_route_main_generates_two_days(monkeypatch, tmp_path, capsys):
    research, select = _route_fixture()
    rp, sp, op = tmp_path / "research.json", tmp_path / "select.json", tmp_path / "route.json"
    _write_json(rp, research)
    _write_json(sp, select)
    monkeypatch.setattr(flow_route, "ROOT", tmp_path)
    monkeypatch.setattr(flow_route, "RESEARCH_PATH", rp)
    monkeypatch.setattr(flow_route, "SELECT_PATH", sp)
    monkeypatch.setattr(flow_route, "OUT_PATH", op)
    monkeypatch.setattr(flow_route, "build_travel_matrix", lambda spots, mode="transit": {})

    flow_route.main()

    result = json.loads(op.read_text(encoding="utf-8"))
    assert len(result["days"]) == 2
    assert [d["date"] for d in result["days"]] == ["2026-12-19", "2026-12-20"]
    spot_counts = [
        sum(1 for it in d["items"]
            if it.get("kind", "spot") == "spot" and it.get("segment") != "continue")
        for d in result["days"]
    ]
    assert spot_counts == [2, 2]
    assert all(d["start_time"] == "09:30" for d in result["days"])
    assert result["totals"]["spot_count"] == 4
    assert all(it["evidence_ids"] == ["ev_0001"]
               for d in result["days"] for it in d["items"]
               if it.get("kind", "spot") == "spot" and it.get("segment") != "continue")
    out = capsys.readouterr().out
    assert "第 1 天" in out and "第 2 天" in out and "已保存" in out


def test_flow_route_main_missing_input(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(flow_route, "RESEARCH_PATH", tmp_path / "no1.json")
    monkeypatch.setattr(flow_route, "SELECT_PATH", tmp_path / "no2.json")
    monkeypatch.setattr(flow_route, "OUT_PATH", tmp_path / "out.json")

    flow_route.main()

    assert "缺少" in capsys.readouterr().out
    assert not (tmp_path / "out.json").exists()


# ==================== flow_research ====================

def test_flow_research_main_saves_evidence_and_verified_items(monkeypatch, tmp_path, capsys):
    fresh = flow_research.TODAY

    def fake_web_search(query, count=5):
        return [
            {"title": "深圳周末去哪", "url": "https://example.com/a",
             "snippet": "莲花山公园适合看城市风光", "media": "示例网",
             "publish_date": fresh, "refer": "ref_1"},
            {"title": "很旧的攻略", "url": "https://example.com/b",
             "snippet": "旧内容", "media": "示例网",
             "publish_date": "2000-01-01", "refer": "ref_2"},
        ]

    def fake_search_poi(city, keyword, limit=5):
        if keyword == "莲花山公园":
            return [{"poi_id": "poi_lotus", "name": "莲花山公园", "address": "福田区红荔路",
                     "category": "旅游景点:公园", "district": "福田区",
                     "lat": 22.553, "lng": 114.057}]
        if keyword == "深圳测试酒店":
            return [{"poi_id": "poi_hotel", "name": "深圳测试酒店", "address": "福田区",
                     "category": "住宿服务:酒店", "district": "福田区",
                     "lat": 22.54, "lng": 114.05}]
        return []

    monkeypatch.setattr(flow_research, "web_search", fake_web_search)
    monkeypatch.setattr(flow_research, "search_poi", fake_search_poi)
    monkeypatch.setattr(flow_research, "extract_candidates", lambda city, evidence: [
        {"name": "莲花山公园", "summary": "适合看城市风光",
         "claim_type": "玩法", "evidence_ids": ["ev_0001"]}
    ])
    monkeypatch.setattr(flow_research, "extract_lodgings", lambda city, c, evidence: [
        {"name": "深圳测试酒店", "area": "福田区", "price_range": "300 元起",
         "summary": "近地铁", "evidence_ids": ["ev_0003"]}
    ])
    monkeypatch.setattr(flow_research, "ROOT", tmp_path)

    flow_research.main()

    result = json.loads(
        (tmp_path / "data" / "dev" / "research_result.json").read_text(encoding="utf-8")
    )
    assert [e["ev_id"] for e in result["evidence"]] == ["ev_0001", "ev_0002", "ev_0003", "ev_0004"]
    assert [e["is_stale"] for e in result["evidence"]] == [False, True, False, True]
    assert result["constraints"] == flow_research.DEMO_CONSTRAINTS
    assert result["assumptions"] == []

    assert len(result["candidates"]) == 1
    cand = result["candidates"][0]
    assert cand["verified"] is True
    assert cand["poi_id"] == "poi_lotus" and cand["name"] == "莲花山公园"
    assert cand["lat"] == 22.553 and cand["lng"] == 114.057
    assert cand["evidence_ids"] == ["ev_0001"]

    assert len(result["lodgings"]) == 1
    lodging = result["lodgings"][0]
    assert lodging["verified"] is True
    assert lodging["name"] == "深圳测试酒店" and lodging["price_range"] == "300 元起"


# ==================== flow_select ====================

def _select_fixture():
    names = ["莲花山公园", "深圳湾公园", "梧桐山", "仙湖植物园", "大梅沙", "欢乐谷"]
    constraints = {
        "city": "深圳", "days": 2, "start_date": "2026-12-19",
        "budget_total": 2000, "party": "solo", "pace": "normal",
        "interests": [], "must_go": ["莲花山公园"],
    }
    research = {
        "constraints": constraints,
        "assumptions": [],
        "evidence": [{
            "ev_id": "ev_0001", "title": "深圳周末去哪", "url": "https://example.com/a",
            "snippet": "适合看城市风光", "source_type": "web", "is_stale": False,
        }],
        "candidates": [
            {"poi_id": f"p{i}", "name": name, "verified": True,
             "category": "旅游景点:公园", "evidence_ids": ["ev_0001"]}
            for i, name in enumerate(names, 1)
        ],
        "lodgings": [],
    }
    picks = [
        {"poi_id": f"p{i}", "reason": f"{names[i - 1]}适合慢慢逛和拍照",
         "evidence_ids": ["ev_0001"]}
        for i in range(1, 7)
    ]
    response = {"picks": picks, "summary": "市区公园与山海结合，节奏轻松不赶路。"}
    return research, constraints, response


def test_flow_select_main_saves_picks(monkeypatch, tmp_path, capsys):
    research, constraints, response = _select_fixture()
    rp, op = tmp_path / "research.json", tmp_path / "select.json"
    _write_json(rp, research)
    monkeypatch.setattr(flow_select, "ROOT", tmp_path)
    monkeypatch.setattr(flow_select, "RESULT_PATH", rp)
    monkeypatch.setattr(flow_select, "OUT_PATH", op)
    monkeypatch.setattr(flow_select, "client", _fake_client(json.dumps(response, ensure_ascii=False)))

    flow_select.main()

    saved = json.loads(op.read_text(encoding="utf-8"))
    assert saved["pick_target"] == 6
    assert len(saved["picks"]) == 6
    assert saved["summary"] == response["summary"]
    assert saved["constraints"] == constraints
    assert "选中" in capsys.readouterr().out


def test_flow_select_main_rejects_wrong_count(monkeypatch, tmp_path, capsys):
    research, _, response = _select_fixture()
    bad = {**response, "picks": response["picks"][:5]}
    rp, op = tmp_path / "research.json", tmp_path / "select.json"
    _write_json(rp, research)
    monkeypatch.setattr(flow_select, "RESULT_PATH", rp)
    monkeypatch.setattr(flow_select, "OUT_PATH", op)
    monkeypatch.setattr(flow_select, "client", _fake_client(json.dumps(bad, ensure_ascii=False)))

    with pytest.raises(AssertionError, match="期望 6 个"):
        flow_select.main()

    assert not op.exists()
    assert "校验失败" in capsys.readouterr().out


# ==================== flow_compose ====================

def _compose_fixture():
    c = {
        "city": "深圳", "days": 2, "start_date": "2026-12-19",
        "budget_total": 2000, "party": "solo", "pace": "normal",
        "interests": [], "must_go": [],
    }
    research = {
        "constraints": c,
        "candidates": [
            {"poi_id": "p1", "name": "莲花山公园", "verified": True,
             "lat": 22.553, "lng": 114.057, "evidence_ids": ["ev_0001"]},
            {"poi_id": "p2", "name": "深圳湾公园", "verified": True,
             "lat": 22.52, "lng": 114.03, "evidence_ids": ["ev_0001"]},
        ],
        "evidence": [
            {"ev_id": "ev_0001", "title": "深圳周末", "url": "https://example.com/a",
             "snippet": "适合看风光", "source_type": "web", "publish_date": "2026-12-10",
             "fetched_at": "2026-12-17", "is_stale": False},
            {"ev_id": "ev_0002", "title": "未引用", "url": "https://example.com/b",
             "snippet": "未引用", "source_type": "web", "publish_date": "2026-12-10",
             "fetched_at": "2026-12-17", "is_stale": False},
        ],
        "lodgings": [
            {"name": "深圳测试酒店", "area": "福田区", "price_range": "", "address": "福田区",
             "poi_id": "poi_h", "verified": True, "evidence_ids": ["ev_0009"]},
            {"name": "未核实酒店", "area": "", "price_range": "", "address": "",
             "poi_id": None, "verified": False, "evidence_ids": []},
        ],
    }
    select = {
        "constraints": c,
        "assumptions": [],
        "picks": [
            {"poi_id": "p1", "reason": "适合看城市风光", "evidence_ids": ["ev_0001"]},
            {"poi_id": "p2", "reason": "适合散步看海", "evidence_ids": ["ev_0001"]},
        ],
        "summary": "安排市区景点。",
    }

    def item(name, arrive, leave, stay, mode, travel_min, travel_km):
        return {"poi_id": name, "name": name, "arrive": arrive, "leave": leave,
                "stay_min": stay, "travel_mode": mode, "travel_min": travel_min,
                "travel_km": travel_km, "reason": "r", "evidence_ids": ["ev_0001"]}

    route = {
        "constraints": c,
        "assumptions": ["每天从第一个景点开始计时（09:30），不排酒店接送"],
        "days": [
            {"day": 1, "date": "2026-12-19", "start_time": "09:30", "end_time": "12:50",
             "total_travel_min": 20, "total_km": 4.0,
             "items": [
                 item("莲花山公园", "09:30", "11:00", 90, None, None, None),
                 item("深圳湾公园", "11:20", "12:50", 90, "地铁/公交（估算）", 20, 4.0),
             ]},
            {"day": 2, "date": "2026-12-20", "start_time": "09:30", "end_time": "11:00",
             "total_travel_min": 0, "total_km": 0.0,
             "items": [item("莲花山公园", "09:30", "11:00", 90, None, None, None)]},
        ],
        "totals": {"spot_count": 3, "total_km": 4.0, "total_travel_min": 20},
    }
    return research, select, route


def _fake_weather(lat, lng, start_date, days):
    return {
        "2026-12-19": {"date": "2026-12-19", "text": "小毛毛雨", "temp_min": 10.7,
                       "temp_max": 17.8, "rain_prob": 78, "sunrise": "06:58", "sunset": "17:43"},
        "2026-12-20": {"date": "2026-12-20", "text": "阴", "temp_min": 6.9,
                       "temp_max": 14.2, "rain_prob": 20, "sunrise": "06:59", "sunset": "17:43"},
    }


def _write_compose_inputs(tmp_path):
    research, select, route = _compose_fixture()
    rp, sp, tp = tmp_path / "research.json", tmp_path / "select.json", tmp_path / "route.json"
    _write_json(rp, research)
    _write_json(sp, select)
    _write_json(tp, route)
    return rp, sp, tp


def test_flow_compose_main_builds_itinerary(monkeypatch, tmp_path, capsys):
    rp, sp, tp = _write_compose_inputs(tmp_path)
    op = tmp_path / "itinerary.json"
    reply = "深圳排了 2 天共 3 个景点，估算花费 245 元，预算 2000 元还剩 1755 元；门票和住宿未核实未计入。"

    monkeypatch.setattr(flow_compose, "ROOT", tmp_path)
    monkeypatch.setattr(flow_compose, "RESEARCH_PATH", rp)
    monkeypatch.setattr(flow_compose, "SELECT_PATH", sp)
    monkeypatch.setattr(flow_compose, "ROUTE_PATH", tp)
    monkeypatch.setattr(flow_compose, "OUT_PATH", op)
    monkeypatch.setattr(flow_compose, "fetch_daily_forecast", _fake_weather)
    monkeypatch.setattr(
        flow_compose, "client",
        _fake_client(json.dumps({"reply": reply}, ensure_ascii=False)),
    )

    flow_compose.main()

    result = json.loads(op.read_text(encoding="utf-8"))
    assert result["reply"] == reply
    assert len(result["days"]) == 2
    assert result["days"][0]["weather"]["text"] == "小毛毛雨"
    assert result["days"][1]["weather"]["rain_prob"] == 20
    assert result["budget"]["estimated_total"] == 245
    assert result["budget"]["remaining_vs_budget"] == 1755
    assert any("降水概率 78%" in w for w in result["warnings"])
    assert any("未核实" in w for w in result["warnings"])
    assert "当前顺序未结合开放时间、日落与天气动态调整" in result["warnings"]

    assert [c["ev_id"] for c in result["citations"]] == ["ev_0001"]
    assert result["lodgings"] == [{
        "name": "深圳测试酒店", "area": "福田区", "price_range": "未核实",
        "address": "福田区", "poi_id": "poi_h", "evidence_ids": ["ev_0009"],
    }]
    assert any("Open-Meteo" in a for a in result["assumptions"])
    assert "最终回复" in capsys.readouterr().out


def test_flow_compose_main_rejects_reply_hiding_unverified_cost(monkeypatch, tmp_path, capsys):
    rp, sp, tp = _write_compose_inputs(tmp_path)
    op = tmp_path / "itinerary.json"

    monkeypatch.setattr(flow_compose, "ROOT", tmp_path)
    monkeypatch.setattr(flow_compose, "RESEARCH_PATH", rp)
    monkeypatch.setattr(flow_compose, "SELECT_PATH", sp)
    monkeypatch.setattr(flow_compose, "ROUTE_PATH", tp)
    monkeypatch.setattr(flow_compose, "OUT_PATH", op)
    monkeypatch.setattr(flow_compose, "fetch_daily_forecast", _fake_weather)
    monkeypatch.setattr(
        flow_compose, "client",
        _fake_client(json.dumps({"reply": "行程排好了，祝您玩得开心。"}, ensure_ascii=False)),
    )

    with pytest.raises(AssertionError, match="未计入费用"):
        flow_compose.main()

    assert not op.exists()
    assert "校验失败" in capsys.readouterr().out


def test_flow_compose_main_survives_weather_failure(monkeypatch, tmp_path):
    rp, sp, tp = _write_compose_inputs(tmp_path)
    op = tmp_path / "itinerary.json"
    reply = "深圳排了 2 天共 3 个景点，估算花费 245 元，预算 2000 元还剩 1755 元；门票和住宿未核实未计入。"

    def broken_weather(*args, **kwargs):
        raise RuntimeError("weather down")

    monkeypatch.setattr(flow_compose, "ROOT", tmp_path)
    monkeypatch.setattr(flow_compose, "RESEARCH_PATH", rp)
    monkeypatch.setattr(flow_compose, "SELECT_PATH", sp)
    monkeypatch.setattr(flow_compose, "ROUTE_PATH", tp)
    monkeypatch.setattr(flow_compose, "OUT_PATH", op)
    monkeypatch.setattr(flow_compose, "fetch_daily_forecast", broken_weather)
    monkeypatch.setattr(
        flow_compose, "client",
        _fake_client(json.dumps({"reply": reply}, ensure_ascii=False)),
    )

    flow_compose.main()

    result = json.loads(op.read_text(encoding="utf-8"))
    assert all(d["weather"] is None for d in result["days"])
    assert "天气未获取" in result["assumptions"]
    assert result["reply"] == reply
