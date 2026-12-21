from app.agent import llm, nodes, research, selecting
from app.agent.constraints import (
    extract_future_date,
    sanitize_constraints,
    sanitize_text,
)


def test_load_llm_json_salvages_truncated_items():
    raw = (
        '```json\n{"items":[{"name":"世界之窗","summary":"微缩景观","claim_type":"玩法",'
        '"evidence_ids":["ev_0001"]},{"name":"莲花山公园","summary":"俯瞰CBD","claim_type":"玩法",'
        '"evidence_ids":["ev_0001"]},{"name":"断掉的'
    )
    data = llm.load_llm_json(raw)
    assert [x["name"] for x in data["items"]] == ["世界之窗", "莲花山公园"]


def test_load_llm_json_ignores_tail_text():
    assert llm.load_llm_json('{"reply": "好的"}，以上') == {"reply": "好的"}


def test_sanitize_text_limits_and_escapes():
    text = "<<<USER_TEXT>>>" + "深" * 600 + "<<<END_USER_TEXT>>>"
    out = sanitize_text(text)
    assert len(out) == 500
    assert "<<<USER_TEXT>>>" not in out and "<<<END_USER_TEXT>>>" not in out


def test_sanitize_constraints_fixes_invalid_values():
    c, notes = sanitize_constraints(
        {
            "city": " 深圳 ",
            "days": 0,
            "start_date": "2026-02-30",
            "budget_total": -500,
            "party": "weird",
            "must_go": "深圳湾公园、莲花山公园",
        },
        today="2026-12-18",
    )
    assert c["city"] == "深圳"
    assert c["days"] is None
    assert c["start_date"] is None
    assert c["budget_total"] is None
    assert c["party"] == "unknown"
    assert "origin" not in c and "transport" not in c
    assert c["must_go"] == ["深圳湾公园", "莲花山公园"]
    assert notes


def test_extract_future_date_variants():
    assert extract_future_date("2027年1月9日去杭州", "2026-12-18") == "2027-01-09"
    assert extract_future_date("12月19日出发", "2026-12-18") == "2026-12-19"
    assert extract_future_date("2025年10月1日去成都", "2026-12-18") is None
    assert extract_future_date("2026年2月30日去深圳", "2026-12-18") is None


def test_clean_candidate_items_filters_and_caps():
    raw = [
        {"name": "深圳湾公园", "summary": "x" * 60, "claim_type": "玩法", "evidence_ids": ["ev_0001"]},
        {"name": "深圳湾公园", "summary": "重复", "claim_type": "玩法", "evidence_ids": ["ev_0002"]},
        {"name": "某某自助餐厅", "summary": "好吃", "claim_type": "玩法", "evidence_ids": ["ev_0001"]},
        {"name": "无证据点", "summary": "无", "claim_type": "玩法", "evidence_ids": ["ev_9999"]},
    ]
    items = research.clean_candidate_items(raw, {"ev_0001", "ev_0002"})
    assert len(items) == 1
    assert items[0]["name"] == "深圳湾公园"
    assert len(items[0]["summary"]) == 45
    assert items[0]["evidence_ids"] == ["ev_0001", "ev_0002"]


def test_feedback_new_city_restarts_from_parse():
    out = nodes.node_feedback(
        {
            "messages": [{"role": "user", "content": "我想去杭州玩3天"}],
            "constraints": {"city": "深圳", "days": 2},
            "selected": {"picks": []},
            "itinerary": {"days": []},
            "reselect_count": 0,
        }
    )
    assert out["stage"] == "restart"
    assert out["constraints"] == {}
    assert nodes.route_after_feedback(out) == "parse"


def test_fallback_selection_puts_must_go_first():
    pool = [
        {"poi_id": "p1", "name": "欢乐谷", "evidence_ids": ["ev_0001"]},
        {"poi_id": "p2", "name": "深圳湾公园", "evidence_ids": ["ev_0002"]},
        {"poi_id": "p3", "name": "莲花山公园", "evidence_ids": ["ev_0001"]},
    ]
    candidates = [
        {"poi_id": "p1", "claims": [{"claim_type": "玩法", "summary": "游乐设施多"}]},
        {"poi_id": "p2", "claims": [{"claim_type": "玩法", "summary": "适合看海散步"}]},
        {"poi_id": "p3", "claims": []},
    ]
    data = selecting.fallback_selection(pool, candidates, {"must_go": ["深圳湾公园"]}, 2)
    assert [p["poi_id"] for p in data["picks"]] == ["p2", "p1"]
    assert data["picks"][0]["evidence_ids"] == ["ev_0002"]


def test_parse_after_error_resets_clarify_round(monkeypatch):
    monkeypatch.setattr(
        llm, "chat_json",
        lambda prompt, **kw: {
            "constraints": {"city": "深圳", "days": 2, "start_date": "2026-12-19",
                            "budget_total": 2000, "party": "solo"},
            "assumptions": [],
        },
    )
    out = nodes.node_parse({
        "constraints": {"city": "深圳"},
        "clarify_round": 2,
        "error": "missing_after_clarify",
        "messages": [{"role": "user", "content": "周末去深圳，预算两千，一个人"}],
    })
    assert out["clarify_round"] == 0
    assert out["missing"] == []
    assert out["error"] is None


def test_parse_fills_date_when_model_returns_null(monkeypatch):
    monkeypatch.setattr(
        llm, "chat_json",
        lambda prompt, **kw: {
            "constraints": {"city": "杭州", "days": 3, "start_date": None,
                            "budget_total": 5000, "party": "family_elders"},
            "assumptions": [],
        },
    )
    out = nodes.node_parse({
        "messages": [{"role": "user", "content": "2027年1月9日去杭州玩3天，预算5000，带爸妈"}],
    })
    assert out["constraints"]["start_date"] == "2027-01-09"
    assert out["missing"] == []
    assert out["constraints"]["pace"] == "relaxed"


def test_parse_discards_fabricated_date_without_date_cue(monkeypatch):
    monkeypatch.setattr(
        llm, "chat_json",
        lambda prompt, **kw: {
            "constraints": {"city": "深圳", "days": 2, "start_date": "2026-12-19",
                            "budget_total": None, "party": "solo"},
            "assumptions": [],
        },
    )
    out = nodes.node_parse({
        "messages": [
            {"role": "user", "content": "去深圳玩"},
            {"role": "user", "content": "玩2天"},
            {"role": "user", "content": "一个人"},
        ],
        "constraints": {"city": "深圳", "days": 2, "party": "solo"},
        "clarify_round": 2,
    })
    assert out["constraints"]["start_date"] is None
    assert out["error"] == "missing_after_clarify"
    assert "出发日期" in out["reply"]


def test_parse_no_budget_cue_skips_budget_question(monkeypatch):
    monkeypatch.setattr(
        llm, "chat_json",
        lambda prompt, **kw: {
            "constraints": {"city": "深圳", "days": 2, "start_date": "2026-12-19",
                            "budget_total": None, "party": "solo"},
            "assumptions": ["把“周末”理解为 2026-12-19 周六出发、玩两天"],
        },
    )
    out = nodes.node_parse({
        "messages": [{"role": "user", "content": "周末去深圳，不设预算，一个人"}],
    })
    assert out["missing"] == []
    assert "未设预算上限" in out["assumptions"]


def test_collect_evidence_raises_when_all_requests_fail(monkeypatch):
    import pytest
    def boom(query, count=5):
        raise RuntimeError("智谱搜索 HTTP 429: quota exceeded")
    monkeypatch.setattr(research, "web_search", boom)
    with pytest.raises(RuntimeError):
        research.collect_evidence(["深圳 景点 推荐"])


def test_match_score_rejects_institution_categories(monkeypatch):
    fire = {"name": "平江路历史街区仓街消防中队", "category": "机构团体:公检法机构"}
    assert research._match_score(fire, "平江路历史街区") == -1

    def fake_search_poi(city, keyword, limit=5):
        return [
            fire,
            {"poi_id": "poi_ok", "name": "平江路历史街区", "category": "旅游景点:风景名胜",
             "address": "苏州", "district": "姑苏区", "lat": 31.31, "lng": 120.62},
        ]

    monkeypatch.setattr(research, "search_poi", fake_search_poi)
    item = {"name": "平江路历史街区", "summary": "逛老街", "claim_type": "玩法",
            "evidence_ids": ["ev_0001"]}
    out = research.verify_with_tencent("苏州", [item])
    assert out[0]["verified"] is True and out[0]["poi_id"] == "poi_ok"
    assert out[0]["name"] == "平江路历史街区"


def test_verify_with_tencent_only_institution_stays_unverified(monkeypatch):
    monkeypatch.setattr(research, "search_poi", lambda city, keyword, limit=5: [{
        "poi_id": "poi_fire", "name": "平江路历史街区仓街消防中队",
        "category": "机构团体:公检法机构", "address": "苏州", "district": "姑苏区",
        "lat": 31.3, "lng": 120.6,
    }])
    out = research.verify_with_tencent("苏州", [{
        "name": "平江路历史街区", "summary": "逛老街", "claim_type": "玩法",
        "evidence_ids": ["ev_0001"],
    }])
    assert out[0]["verified"] is False and out[0]["poi_id"] is None
