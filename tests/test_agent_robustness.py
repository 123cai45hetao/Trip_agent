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
    assert "这几项" not in out["reply"]


def test_parse_same_thread_after_abort_keeps_previous_constraints(monkeypatch):
    """两轮仍缺 → aborted 后，同 thread 再发一句要接得上之前抽好的约束（#5 后端保障）。"""
    monkeypatch.setattr(nodes, "TODAY", "2026-12-23")
    monkeypatch.setattr(
        llm, "chat_json",
        lambda prompt, **kw: {
            "constraints": {"city": None, "days": None, "start_date": "2027-12-12",
                            "budget_total": None, "party": None},
            "assumptions": [],
        },
    )
    out = nodes.node_parse({
        "messages": [
            {"role": "user", "content": "去深圳玩两天，和朋友一起，预算3000"},
            {"role": "user", "content": "深圳"},
            {"role": "user", "content": "深圳"},
            {"role": "user", "content": "12月12日"},
        ],
        "constraints": {"city": "深圳", "days": 2, "start_date": None,
                        "budget_total": 3000, "party": "friends"},
        "error": "missing_after_clarify",
        "clarify_round": 2,
    })
    assert out["error"] is None
    assert out["clarify_round"] == 0
    assert out["constraints"]["city"] == "深圳"
    assert out["constraints"]["days"] == 2
    assert out["constraints"]["party"] == "friends"
    assert out["constraints"]["budget_total"] == 3000
    assert out["constraints"]["start_date"] == "2027-12-12"
    assert out["missing"] == []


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


def test_collect_evidence_partial_failure_reports_warning(monkeypatch):
    def fake(query, count=5):
        if "失败" in query:
            raise RuntimeError("网络超时")
        return [{"title": "t", "url": "https://example.com/1", "snippet": "s",
                 "publish_date": "2026-12-01"}]

    monkeypatch.setattr(research, "web_search", fake)
    report = {}
    ev = research.collect_evidence(["失败 查询", "正常 查询"], report=report)
    assert len(ev) == 1
    assert report["ok_calls"] == 1 and report["failed_queries"] == 1
    assert report["budget_exceeded"] is False
    warnings = nodes._search_report_warnings(report)
    assert len(warnings) == 1 and "有 1 条没成功" in warnings[0]


def test_collect_evidence_respects_total_budget(monkeypatch):
    calls = []

    def fake(query, count=5):
        calls.append(query)
        return []

    monkeypatch.setattr(research, "web_search", fake)
    ticks = iter([0.0, 0.0, 61.0])  # started=0；第 1 条放行，第 2 条检查时已超 60s 预算
    report = {}
    ev = research.collect_evidence(
        ["q1", "q2", "q3"], clock=lambda: next(ticks), report=report
    )
    assert ev == []
    assert calls == ["q1"]
    assert report["skipped_for_budget"] == 2 and report["budget_exceeded"] is True
    assert "还有 2 条没来得及查" in nodes._search_report_warnings(report)[0]


def test_node_research_reports_partial_and_lodging_search_warnings(monkeypatch):
    def fake_search(query, count=5):
        if "酒店" in query or "民宿" in query:
            raise RuntimeError("网络超时")
        if "必去景点" in query:
            raise RuntimeError("网络超时")
        return [{"title": "布达拉宫攻略", "url": "https://example.com/p",
                 "snippet": "布达拉宫在拉萨", "publish_date": "2026-12-01"}]

    monkeypatch.setattr(research, "web_search", fake_search)
    monkeypatch.setattr(
        research, "extract_candidates",
        lambda city, evidence, kp: [{"name": "布达拉宫", "summary": "拉萨地标",
                                     "claim_type": "玩法", "evidence_ids": ["ev_0001"]}],
    )
    out = nodes.node_research({
        "constraints": {"city": "拉萨", "days": 2, "party": "solo", "interests": []},
        "kb": {"spots": [], "holiday": {}, "matched_terms": []},
    })
    assert out["stage"] == "research"
    assert out["raw_candidates"][0]["name"] == "布达拉宫"
    warnings = out["research_warnings"]
    assert any("有 1 条没成功" in w for w in warnings)
    assert any("住宿线索没搜到" in w for w in warnings)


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


def _spot_item(name="世界之窗"):
    return {"name": name, "summary": "打卡", "claim_type": "玩法", "evidence_ids": ["ev_0001"]}


def _tencent_hit(name, pid="poi_1"):
    return {"poi_id": pid, "name": name, "address": "深圳", "category": "旅游景点:风景名胜",
            "district": "南山区", "lat": 22.5, "lng": 113.9}


def test_node_poi_verify_quota_exhausted_gives_specific_error(monkeypatch):
    def boom(city, keyword, limit=5):
        raise RuntimeError("腾讯地点搜索失败: status=121 此key每日调用量已达到上限")

    monkeypatch.setattr(research, "search_poi", boom)
    out = nodes.node_poi_verify({
        "constraints": {"city": "深圳"},
        "raw_candidates": [_spot_item("世界之窗"), _spot_item("欢乐谷")],
        "raw_lodgings": [],
    })
    assert out["error"] == "poi_verify_quota"
    assert "额度" in out["reply"]
    assert all(c["verified"] is False for c in out["candidates"])


def test_node_poi_verify_network_failure_is_not_reported_as_no_match(monkeypatch):
    def boom(city, keyword, limit=5):
        raise RuntimeError("腾讯地点搜索请求失败: TimeoutError('timed out')")

    monkeypatch.setattr(research, "search_poi", boom)
    out = nodes.node_poi_verify({
        "constraints": {"city": "深圳"},
        "raw_candidates": [_spot_item()],
        "raw_lodgings": [],
    })
    assert out["error"] == "poi_verify_unavailable"
    assert "腾讯地图" in out["reply"] and "核实到真实位置" not in out["reply"]


def test_node_poi_verify_all_searched_but_unmatched_keeps_original_error(monkeypatch):
    monkeypatch.setattr(research, "search_poi", lambda city, keyword, limit=5: [])
    out = nodes.node_poi_verify({
        "constraints": {"city": "深圳"},
        "raw_candidates": [_spot_item()],
        "raw_lodgings": [],
    })
    assert out["error"] == "no_verified_candidates"
    assert "核实到真实位置" in out["reply"]


def test_node_poi_verify_partial_quota_keeps_verified_and_warns(monkeypatch):
    def fake(city, keyword, limit=5):
        if keyword == "世界之窗":
            return [_tencent_hit("世界之窗")]
        raise RuntimeError("腾讯地点搜索失败: status=121 此key每日调用量已达到上限")

    monkeypatch.setattr(research, "search_poi", fake)
    out = nodes.node_poi_verify({
        "constraints": {"city": "深圳"},
        "raw_candidates": [_spot_item("世界之窗"), _spot_item("欢乐谷")],
        "raw_lodgings": [],
    })
    assert "error" not in out
    assert any(c["verified"] for c in out["candidates"])
    assert any("额度" in w for w in out["research_warnings"])


def test_node_poi_verify_lodging_failure_adds_warning_without_blocking(monkeypatch):
    def fake(city, keyword, limit=5):
        if keyword == "世界之窗":
            return [_tencent_hit("世界之窗")]
        raise RuntimeError("腾讯地点搜索请求失败: ConnectionError('reset')")

    monkeypatch.setattr(research, "search_poi", fake)
    lodging = {"name": "深圳湾大酒店", "area": "南山", "price_range": "500-800",
               "summary": "", "evidence_ids": []}
    out = nodes.node_poi_verify({
        "constraints": {"city": "深圳"},
        "raw_candidates": [_spot_item("世界之窗")],
        "raw_lodgings": [lodging],
    })
    assert "error" not in out
    assert any("住宿的腾讯地图核实" in w for w in out["research_warnings"])
