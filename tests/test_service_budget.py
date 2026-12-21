from app.services.budget import build_budget


def _day(modes):
    return {"items": [{"travel_mode": m} for m in modes]}


def _route_result():
    return {
        "days": [
            _day([None, "地铁/公交（估算）", "步行（估算）", "地铁/公交（估算）"]),
            _day(["步行（估算）"]),
        ]
    }


def test_budget_solo_two_days():
    b = build_budget(_route_result(), {"party": "solo", "budget_total": 300})
    assert b["persons"] == 1
    assert b["estimated_total"] == 250
    assert b["remaining_vs_budget"] == 50
    assert b["over_budget"] is False

    by_cat = {it["category"]: it for it in b["items"]}
    assert by_cat["餐饮"]["amount"] == 240
    assert by_cat["市内交通"]["amount"] == 10
    assert by_cat["门票"]["amount"] is None
    assert by_cat["住宿"]["amount"] is None
    assert "未核实" in by_cat["门票"]["note"]
    assert "1 晚" in by_cat["住宿"]["note"]
    assert any("未核实" in w for w in b["warnings"])
    assert "同行人数按 1 人计" in b["assumptions"]


def test_budget_non_solo_defaults_to_two_people():
    b = build_budget(_route_result(), {"party": "family_kids", "budget_total": None})
    assert b["persons"] == 2
    assert b["estimated_total"] == 500
    assert b["remaining_vs_budget"] is None
    assert b["over_budget"] is False
    assert any("未明确" in a and "2 人" in a for a in b["assumptions"])


def test_budget_over_budget_warning():
    b = build_budget(_route_result(), {"party": "solo", "budget_total": 100})
    assert b["remaining_vs_budget"] == -150
    assert b["over_budget"] is True
    assert any("超出预算 150 元" in w for w in b["warnings"])


def test_budget_walking_only_no_transit_cost():
    route = {"days": [_day([None, "步行（估算）"])]}
    b = build_budget(route, {"party": "solo", "budget_total": 500})
    by_cat = {it["category"]: it for it in b["items"]}
    assert by_cat["市内交通"]["amount"] == 0
    assert "0 段" in by_cat["市内交通"]["note"]


def test_budget_one_day_trip_has_no_lodging():
    route = {"days": [_day([None, "地铁/公交（估算）"])]}
    b = build_budget(route, {"party": "solo", "budget_total": 1000})
    lodging = next(it for it in b["items"] if it["category"] == "住宿")
    assert lodging["amount"] is None
    assert lodging["note"] == "当天往返，无需住宿"
    assert b["estimated_total"] == 120 + 5
