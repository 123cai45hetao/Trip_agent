import copy
import json

import pytest

import flow_compose
import flow_parse
import flow_select


# ==================== flow_parse ====================

def test_derive_pace():
    assert flow_parse.derive_pace("family_kids") == "relaxed"
    assert flow_parse.derive_pace("family_elders") == "relaxed"
    assert flow_parse.derive_pace("solo") == "normal"
    assert flow_parse.derive_pace("couple") == "normal"
    assert flow_parse.derive_pace(None) == "normal"


def test_merge_constraints_keeps_old_values_when_new_is_blank():
    prev = {
        "city": "深圳", "days": 2, "start_date": "2026-12-19",
        "budget_total": None, "party": None,
        "interests": ["海景"], "must_go": ["深圳湾公园"],
    }
    new = {
        "city": None, "days": None, "start_date": "2026-12-20",
        "budget_total": 2000, "party": "solo",
        "interests": [], "must_go": [], "not_a_field": "x",
    }
    out = flow_parse.merge_constraints(prev, new)
    assert out["city"] == "深圳"
    assert out["days"] == 2
    assert out["start_date"] == "2026-12-20"
    assert out["budget_total"] == 2000
    assert out["party"] == "solo"
    assert out["interests"] == ["海景"]
    assert out["must_go"] == ["深圳湾公园"]
    assert "not_a_field" not in out
    assert "origin" not in out and "transport" not in out


def test_compute_missing_uses_core_field_order_and_budget_rule():
    c = {"city": "深圳", "days": 2, "start_date": None, "budget_total": None, "party": None}
    assert flow_parse.compute_missing(c, []) == ["start_date", "budget_total", "party"]

    c2 = {"city": "深圳", "days": 2, "start_date": None, "budget_total": None, "party": "solo"}
    assert flow_parse.compute_missing(c2, ["未设预算上限"]) == ["start_date"]

    c3 = {"city": "深圳", "days": 2, "start_date": "2026-12-19", "budget_total": 2000, "party": "solo"}
    assert flow_parse.compute_missing(c3, []) == []


@pytest.mark.parametrize(
    "raw",
    [
        '{"ok": 1}',
        '```json\n{"ok": 1}\n```',
        '```\n{"ok": 1}\n```',
    ],
)
def test_load_llm_json_accepts_plain_and_fenced(raw):
    assert flow_parse.load_llm_json(raw) == {"ok": 1}


def test_run_turn_merges_and_recomputes_missing(monkeypatch):
    calls = []

    def fake_parse(text, prev):
        calls.append((text, dict(prev)))
        if text == "周末去深圳":
            return {
                "constraints": {"city": "深圳", "days": 2, "start_date": "2026-12-19"},
                "assumptions": ["把“周末”理解为 2026-12-19 周六出发、玩两天"],
                "missing": ["whatever-model-said"],
            }
        return {
            "constraints": {"city": None, "days": None, "start_date": None,
                            "budget_total": 2000, "party": "solo"},
            "assumptions": [],
        }

    monkeypatch.setattr(flow_parse, "parse_once", fake_parse)

    state = {"constraints": {}, "assumptions": []}
    assert flow_parse.run_turn("周末去深圳", state) == ["budget_total", "party"]
    assert state["constraints"]["city"] == "深圳"
    assert state["constraints"]["pace"] == "normal"
    assert len(state["assumptions"]) == 1

    assert flow_parse.run_turn("预算两千，一个人", state) == []
    assert calls[1][1]["city"] == "深圳"
    assert state["constraints"] == {
        "city": "深圳", "days": 2, "start_date": "2026-12-19",
        "budget_total": 2000, "party": "solo", "pace": "normal",
        "interests": [], "must_go": [],
    }
    assert len(state["assumptions"]) == 1


def test_run_turn_derives_relaxed_pace_for_elders(monkeypatch):
    monkeypatch.setattr(
        flow_parse, "parse_once",
        lambda text, prev: {"constraints": {"party": "family_elders"}, "assumptions": []},
    )
    state = {"constraints": {}, "assumptions": []}
    flow_parse.run_turn("带爸妈去", state)
    assert state["constraints"]["pace"] == "relaxed"


# ==================== flow_select ====================

def test_select_per_day():
    assert flow_select.per_day("family_kids") == 2
    assert flow_select.per_day("family_elders") == 2
    assert flow_select.per_day("solo") == 4
    assert flow_select.per_day("friends") == 3
    assert flow_select.per_day(None) == 3


def test_select_load_llm_json_tolerates_fence_and_tail_quotes():
    assert flow_select.load_llm_json('{"a": 1}') == {"a": 1}
    assert flow_select.load_llm_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert flow_select.load_llm_json('{"a": 1}"') == {"a": 1}

    with pytest.raises(ValueError):
        flow_select.load_llm_json('{"a": 1} trailing')


def _make_research(n_verified=8, days=2, party="solo", broken_evidence=False):
    evidence = [
        {"ev_id": "ev_0001", "title": "深圳周末去哪", "url": "https://example.com/a",
         "snippet": "长" * 500, "source_type": "web", "is_stale": False},
        {"ev_id": "ev_0002", "title": "未引用的证据", "url": "https://example.com/b",
         "snippet": "未引用", "source_type": "web", "is_stale": False},
    ]
    candidates = []
    for i in range(1, n_verified + 1):
        candidates.append({
            "poi_id": f"p{i}", "name": f"景点{i}", "verified": True,
            "category": "旅游景点:公园",
            "evidence_ids": ["ev_9999"] if broken_evidence else ["ev_0001"],
        })
    candidates.append({
        "poi_id": "unverified_1", "name": "未核实景点", "verified": False,
        "category": "旅游景点:公园", "evidence_ids": ["ev_0002"],
    })
    return {
        "constraints": {"city": "深圳", "days": days, "party": party,
                         "must_go": [], "interests": []},
        "evidence": evidence,
        "candidates": candidates,
    }


@pytest.mark.parametrize(
    "n_verified, days, party, expected_target",
    [
        (8, 2, "solo", 8),
        (8, 2, "family_elders", 4),
        (8, 1, "solo", 4),
        (8, 1, "friends", 3),
        (1, 2, "solo", 1),
    ],
)
def test_select_build_inputs_target(n_verified, days, party, expected_target):
    c, pool, evs, target = flow_select.build_inputs(
        _make_research(n_verified=n_verified, days=days, party=party)
    )
    assert target == expected_target
    assert len(pool) == n_verified
    assert all(p["poi_id"].startswith("p") for p in pool)
    assert all(p["evidence_ids"] == ["ev_0001"] for p in pool)
    assert [e["ev_id"] for e in evs] == ["ev_0001"]
    assert len(evs[0]["snippet"]) == 400
    assert set(pool[0]) == {
        "poi_id", "name", "category", "tags",
        "activities", "best_for", "evidence_ids",
    }


def test_select_build_inputs_rejects_unknown_evidence():
    with pytest.raises(AssertionError, match="不存在的证据"):
        flow_select.build_inputs(_make_research(broken_evidence=True))


def _selection_case():
    pool = [
        {"poi_id": "p1", "name": "莲花山公园", "evidence_ids": ["ev_0001"]},
        {"poi_id": "p2", "name": "深圳湾公园", "evidence_ids": ["ev_0001", "ev_0002"]},
    ]
    evidence = [
        {"ev_id": "ev_0001", "snippet": "莲花山公园适合看城市风光"},
        {"ev_id": "ev_0002", "snippet": "深圳湾公园适合骑行散步"},
    ]
    constraints = {"city": "深圳", "days": 2, "party": "solo",
                   "must_go": ["莲花山公园"], "interests": []}
    data = {
        "picks": [
            {"poi_id": "p1", "reason": "山顶可俯瞰城市风光", "evidence_ids": ["ev_0001"]},
            {"poi_id": "p2", "reason": "滨海步道适合散步骑行", "evidence_ids": ["ev_0001", "ev_0002"]},
        ],
        "summary": "两个公园都在市区，交通方便。",
    }
    return data, pool, evidence, constraints, 2


def test_validate_selection_passes_valid_data():
    flow_select.validate_selection(*_selection_case())


def test_validate_selection_rejects_wrong_fields():
    data, pool, evidence, constraints, target = _selection_case()

    bad_top = copy.deepcopy(data)
    bad_top["extra"] = 1
    with pytest.raises(AssertionError, match="顶层字段"):
        flow_select.validate_selection(bad_top, pool, evidence, constraints, target)

    bad_pick = copy.deepcopy(data)
    bad_pick["picks"][0]["foo"] = "bar"
    with pytest.raises(AssertionError, match="pick 字段"):
        flow_select.validate_selection(bad_pick, pool, evidence, constraints, target)


def test_validate_selection_rejects_count_and_duplicates():
    data, pool, evidence, constraints, target = _selection_case()

    with pytest.raises(AssertionError, match="期望 2 个"):
        flow_select.validate_selection(
            {"picks": [data["picks"][0]], "summary": "只有一条"}, pool, evidence, constraints, target
        )

    dup = copy.deepcopy(data)
    dup["picks"][1]["poi_id"] = "p1"
    dup["picks"][1]["evidence_ids"] = ["ev_0001"]
    with pytest.raises(AssertionError, match="有重复"):
        flow_select.validate_selection(dup, pool, evidence, constraints, target)


def test_validate_selection_rejects_out_of_pool_and_missing_must_go():
    data, pool, evidence, constraints, target = _selection_case()

    outside = copy.deepcopy(data)
    outside["picks"][1]["poi_id"] = "p_not_exist"
    with pytest.raises(AssertionError, match="候选池外"):
        flow_select.validate_selection(outside, pool, evidence, constraints, target)

    pool2 = pool + [{"poi_id": "p3", "name": "大梅沙海滨公园", "evidence_ids": ["ev_0001"]}]
    no_must = copy.deepcopy(data)
    no_must["picks"] = [
        {"poi_id": "p2", "reason": "滨海步道适合散步骑行", "evidence_ids": ["ev_0001"]},
        {"poi_id": "p3", "reason": "沙滩细软适合玩水晒太阳", "evidence_ids": ["ev_0001"]},
    ]
    with pytest.raises(AssertionError, match="必去点"):
        flow_select.validate_selection(no_must, pool2, evidence, constraints, target)


@pytest.mark.parametrize(
    "mutate, match",
    [
        (lambda d: d["picks"][0].update(reason="模型推荐这里"), "禁用词"),
        (lambda d: d["picks"][0].update(reason="好"), "理由长度"),
        (lambda d: d["picks"][0].update(evidence_ids=[]), "缺少 evidence_ids"),
        (lambda d: d["picks"][0].update(evidence_ids=["ev_0002"]), "不属于它的证据"),
        (lambda d: d["picks"][0].update(reason="门票 98765 元很划算"), "输入外的数字"),
        (lambda d: d.update(summary="已根据模型生成"), "summary 出现禁用词"),
        (lambda d: d.update(summary=""), "summary 长度"),
    ],
)
def test_validate_selection_rejects_bad_reason_and_summary(mutate, match):
    data, pool, evidence, constraints, target = _selection_case()
    mutate(data)
    with pytest.raises(AssertionError, match=match):
        flow_select.validate_selection(data, pool, evidence, constraints, target)


# ==================== flow_compose ====================

def test_compose_collect_numbers():
    nums = flow_compose.collect_numbers({
        "a": 12.6,
        "b": "共 30 元，12 点出发",
        "c": [True, None, 3],
        "d": {"nested": 3.0},
    })
    assert "12.6" in nums and "12" in nums and "13" in nums
    assert "30" in nums and "3" in nums
    assert "3.0" in nums
    assert "true" not in {x.lower() for x in nums}


def test_compose_load_llm_json():
    assert flow_compose.load_llm_json('{"reply": "ok"}') == {"reply": "ok"}
    assert flow_compose.load_llm_json('```json\n{"reply": "ok"}\n```') == {"reply": "ok"}
    with pytest.raises(ValueError):
        flow_compose.load_llm_json('{"reply": "ok"} junk')
