import pytest

from app.solver.route import (
    add_minutes,
    build_day,
    distance_km,
    leg_estimate,
    order_spots,
    split_days,
    stay_minutes,
)


def _spot(poi_id: str, lng: float, lat: float = 22.54, category: str = "公园", rank: int = 0) -> dict:
    return {
        "poi_id": poi_id,
        "name": poi_id,
        "lng": lng,
        "lat": lat,
        "category": category,
        "selection_rank": rank,
        "reason": "示例理由",
        "evidence_ids": ["ev_0001"],
    }


def test_stay_minutes_by_category():
    assert stay_minutes("游乐场") == 180
    assert stay_minutes("旅游景点:国家级景点") == 150
    assert stay_minutes("风景名胜") == 120
    assert stay_minutes("植物园") == 120
    assert stay_minutes("博物馆") == 120
    assert stay_minutes("公园") == 90
    assert stay_minutes("餐饮") == 120
    assert stay_minutes(None) == 120


def test_distance_km_same_point_and_known_offset():
    a = {"lat": 22.5431, "lng": 114.0579}
    b = {"lat": 22.5431, "lng": 114.0679}
    assert distance_km(a, dict(a)) == pytest.approx(0.0)
    assert distance_km(a, b) == pytest.approx(1.025, abs=0.01)
    assert distance_km(a, b) == pytest.approx(distance_km(b, a))


@pytest.mark.parametrize(
    "km, expected_mode, expected_minutes",
    [
        (0.0, "步行（估算）", 5),
        (0.5, "步行（估算）", 5),
        (1.5, "步行（估算）", 20),
        (1.6, "地铁/公交（估算）", 15),
        (2.0, "地铁/公交（估算）", 15),
        (5.0, "地铁/公交（估算）", 25),
        (10.5, "地铁/公交（估算）", 45),
    ],
)
def test_leg_estimate(km, expected_mode, expected_minutes):
    assert leg_estimate(km) == (expected_mode, expected_minutes)


def test_split_days_sorts_by_lng_and_slices():
    spots = [_spot("east", 114.09), _spot("west", 114.01), _spot("mid", 114.05)]
    groups = split_days(spots, 2)
    assert [[s["poi_id"] for s in g] for g in groups] == [["west", "mid"], ["east"]]

    four_days = split_days(spots, 4)
    assert [[s["poi_id"] for s in g] for g in four_days] == [["west"], ["mid"], ["east"]]


def test_split_days_edge_cases():
    spots = [_spot("a", 114.0), _spot("b", 114.1)]
    assert split_days(spots, 1) == [spots]
    assert split_days([], 2) == [[]]


def test_order_spots_small_returns_shortest_and_stable():
    spots = [_spot("A", 114.00, rank=0), _spot("C", 114.01, rank=2), _spot("B", 114.02, rank=1)]
    order, km = order_spots(spots)
    assert [s["poi_id"] for s in order] == ["A", "C", "B"]
    expected_km = distance_km(spots[0], spots[1]) + distance_km(spots[1], spots[2])
    assert km == pytest.approx(expected_km)

    single, zero = order_spots([spots[0]])
    assert single == [spots[0]] and zero == 0.0
    assert order_spots([]) == ([], 0.0)


def test_order_spots_tie_breaks_by_selection_rank():
    a = {"poi_id": "a", "lng": 114.0, "lat": 22.54, "selection_rank": 1}
    b = {"poi_id": "b", "lng": 114.01, "lat": 22.54, "selection_rank": 0}
    order, _ = order_spots([a, b])
    assert [s["poi_id"] for s in order] == ["b", "a"]


def test_order_spots_more_than_eight_uses_nearest_neighbor_multi_start():
    lngs = [114.00, 114.01, 114.02, 114.03, 114.04, 114.05, 114.06, 114.07, 114.08]
    spots = [_spot(f"p{i}", lng, rank=i) for i, lng in enumerate(lngs)]
    shuffled = [spots[4], spots[0], spots[8], spots[2], spots[6], spots[1], spots[7], spots[3], spots[5]]
    order, km = order_spots(shuffled)
    ids = [s["poi_id"] for s in order]
    assert len(ids) == 9 and set(ids) == {s["poi_id"] for s in shuffled}
    assert ids == sorted(ids) or ids == sorted(ids, reverse=True)
    assert km == pytest.approx(distance_km(spots[0], spots[-1]))


def test_add_minutes():
    assert add_minutes("09:30", 90) == "11:00"
    assert add_minutes("10:00", 0) == "10:00"
    assert add_minutes("23:50", 30) == "00:20"


def test_build_day_timeline_and_fields():
    spots = [
        _spot("p1", 114.05, category="公园", rank=0),
        _spot("p2", 114.07, category="风景名胜", rank=1),
        _spot("p3", 114.06, category="博物馆", rank=2),
    ]
    day = build_day(spots, start_time="09:30")
    items = day["items"]
    spot_items = [it for it in items if it.get("kind", "spot") == "spot"]
    spot_heads = [it for it in spot_items if it.get("segment") != "continue"]
    meal_items = [it for it in items if it.get("kind") in ("lunch", "dinner")]

    assert day["start_time"] == "09:30"
    assert len(spot_heads) == 3
    assert [m["kind"] for m in meal_items] == ["lunch"]
    assert meal_items[0]["arrive"] == "11:30" and meal_items[0]["leave"] == "13:00"
    # 餐占位夹在被它打断的景点两段之间：p1 → p3前半 → 午餐 → p3续 → p2
    assert [it.get("kind", "spot") for it in items] == ["spot", "spot", "lunch", "spot", "spot"]
    assert [it.get("segment") for it in items] == [None, "start", None, "continue", None]
    assert [it["poi_id"] for it in spot_heads] == ["p1", "p3", "p2"]

    assert spot_heads[0]["arrive"] == "09:30"
    assert spot_heads[0]["travel_mode"] is None and spot_heads[0]["travel_min"] is None
    assert spot_heads[0]["travel_km"] is None

    for it in spot_items:
        assert set(it) >= {
            "kind", "poi_id", "name", "arrive", "leave", "stay_min",
            "travel_mode", "travel_min", "travel_km", "reason", "evidence_ids",
        }
        assert add_minutes(it["arrive"], it["stay_min"]) == it["leave"]

    p3_items = [it for it in spot_items if it["poi_id"] == "p3"]
    assert sum(it["stay_min"] for it in p3_items) == stay_minutes("博物馆")
    assert p3_items[0]["arrive"] == "11:10" and p3_items[0]["leave"] == "11:30"
    assert p3_items[1]["arrive"] == "13:00" and p3_items[1]["leave"] == "14:40"
    assert p3_items[1]["travel_mode"] is None and p3_items[1]["evidence_ids"] == []
    assert p3_items[1]["reason"] == ""

    assert add_minutes("11:00", p3_items[0]["travel_min"]) == "11:10"
    assert add_minutes(p3_items[1]["leave"], spot_heads[2]["travel_min"]) == spot_heads[2]["arrive"]
    assert day["end_time"] == spot_heads[-1]["leave"]
    assert day["total_travel_min"] == sum(it["travel_min"] or 0 for it in spot_items)
    order, _ = order_spots(spots)
    expected_km = round(sum(distance_km(order[i], order[i + 1]) for i in range(len(order) - 1)), 1)
    assert day["total_km"] == expected_km


def test_build_day_meal_pause_resume_after_dark():
    spots = [_spot("p1", 114.05, category="公园")]
    day = build_day(spots, start_time="18:30")
    items = day["items"]
    assert [it.get("kind", "spot") for it in items] == ["spot", "dinner", "spot"]
    assert [it.get("segment") for it in items] == ["start", None, "continue"]
    assert items[0]["arrive"] == "18:30" and items[0]["leave"] == "19:00" and items[0]["stay_min"] == 30
    assert items[1]["arrive"] == "19:00" and items[1]["leave"] == "20:30"
    assert items[2]["arrive"] == "20:30" and items[2]["leave"] == "21:30" and items[2]["stay_min"] == 60
    assert day["end_time"] == "21:30"


def test_build_day_no_evening_marks_unplaced():
    spots = [_spot("p1", 114.05, category="公园")]
    day = build_day(spots, start_time="18:30", no_evening=True)
    assert day["items"] == []
    assert day["unplaced"] == ["p1"]
    assert day["end_time"] == "18:30"

    ok = build_day(spots, start_time="09:30", no_evening=True)
    assert ok["unplaced"] == []
    assert [it.get("kind", "spot") for it in ok["items"]] == ["spot", "dinner"]
    assert ok["items"][0]["arrive"] == "09:30" and ok["items"][0]["leave"] == "11:00"
    assert ok["items"][1]["arrive"] == "19:00" and ok["items"][1]["leave"] == "20:30"
    assert ok["end_time"] == "20:30"


def test_build_day_no_evening_only_lunch_pause_and_dinner_after_spots():
    spots = [_spot("p1", 114.05, category="公园")]  # 停留 90 分钟
    day = build_day(spots, start_time="10:20", no_evening=True)
    items = day["items"]
    # 10:20 起跨午餐：10:20–11:30 景点 → 午餐 → 13:00–13:20 景点续；不因晚餐打断，结束补 19:00–20:30 晚餐占位
    assert [it.get("kind", "spot") for it in items] == ["spot", "lunch", "spot", "dinner"]
    assert [it.get("segment") for it in items] == ["start", None, "continue", None]
    assert items[0]["arrive"] == "10:20" and items[0]["leave"] == "11:30"
    assert items[1]["arrive"] == "11:30" and items[1]["leave"] == "13:00"
    assert items[2]["arrive"] == "13:00" and items[2]["leave"] == "13:20"
    assert items[3]["arrive"] == "19:00" and items[3]["leave"] == "20:30"
    assert day["unplaced"] == [] and day["end_time"] == "20:30"


def test_build_day_with_real_matrix_uses_tencent_legs():
    spots = [_spot("p1", 114.05), _spot("p2", 114.07), _spot("p3", 114.06)]
    matrix = {
        ("p1", "p2"): {"mode": "transit", "duration_min": 30, "distance_km": 5.5,
                       "source": "tencent", "estimated": False},
        ("p2", "p1"): {"mode": "transit", "duration_min": 30, "distance_km": 5.5,
                       "source": "tencent", "estimated": False},
        ("p2", "p3"): {"mode": "transit", "duration_min": 20, "distance_km": 3.0,
                       "source": "tencent", "estimated": False},
        ("p3", "p2"): {"mode": "transit", "duration_min": 20, "distance_km": 3.0,
                       "source": "tencent", "estimated": False},
        ("p1", "p3"): {"mode": "transit", "duration_min": 15, "distance_km": 2.5,
                       "source": "tencent", "estimated": False},
        ("p3", "p1"): {"mode": "transit", "duration_min": 15, "distance_km": 2.5,
                       "source": "tencent", "estimated": False},
    }
    day = build_day(spots, start_time="13:30", matrix=matrix)
    items = day["items"]
    spot_items = [it for it in items if it.get("kind", "spot") == "spot"]
    # 最优顺序按分钟数：p1→p3→p2 = 15+20=35，p1→p2→p3 = 30+20=50
    assert [it["poi_id"] for it in spot_items] == ["p1", "p3", "p2"]
    assert spot_items[1]["travel_mode"] == "地铁/公交（腾讯路线）"
    assert spot_items[1]["travel_min"] == 15 and spot_items[1]["travel_km"] == 2.5
    assert day["total_travel_min"] == 35
    assert day["total_km"] == 5.5


def test_build_travel_matrix_uses_cache_and_marks_estimate(tmp_path):
    from app.solver import matrix as matrix_mod

    spots = [
        {"poi_id": "a", "lat": 22.54, "lng": 114.05},
        {"poi_id": "b", "lat": 22.55, "lng": 114.06},
        {"poi_id": "c", "lat": 22.56, "lng": 114.07},
    ]
    calls = []

    def fake_fetcher(mode, a, b):
        calls.append((mode, a["poi_id"], b["poi_id"]))
        return {"mode": mode, "duration_min": 25, "distance_km": 4.2, "source": "tencent"}

    cache = tmp_path / "route_cache.sqlite"
    m1 = matrix_mod.build_travel_matrix(spots, mode="transit", cache_path=cache,
                                        min_interval=0, fetcher=fake_fetcher, sleeper=lambda s: None)
    assert len(calls) == 3
    assert m1[("a", "b")]["duration_min"] == 25
    assert m1[("b", "a")]["duration_min"] == 25

    calls.clear()
    m2 = matrix_mod.build_travel_matrix(spots, mode="transit", cache_path=cache,
                                        min_interval=0, fetcher=fake_fetcher, sleeper=lambda s: None)
    assert calls == []
    assert m2[("a", "c")]["source"] == "tencent"

    def broken(mode, a, b):
        raise RuntimeError("route api down")

    m3 = matrix_mod.build_travel_matrix(spots, mode="transit", cache_path=None,
                                        min_interval=0, fetcher=broken, retries=0, sleeper=lambda s: None)
    assert m3[("a", "b")]["estimated"] is True
    assert m3[("a", "b")]["source"] == "estimate"


def test_build_day_with_lodging_anchor_round_trip():
    from app.solver.route import choose_lodging

    anchor = {"poi_id": "hotel", "name": "测试酒店", "address": "福田区",
              "lat": 22.540, "lng": 114.050, "verified": True}
    spots = [
        _spot("p1", 114.06, lat=22.54, rank=0),
        _spot("p2", 114.08, lat=22.54, rank=1),
    ]
    matrix = {
        ("hotel", "p1"): {"mode": "transit", "duration_min": 10, "distance_km": 2.0,
                           "source": "tencent", "estimated": False},
        ("p1", "hotel"): {"mode": "transit", "duration_min": 10, "distance_km": 2.0,
                           "source": "tencent", "estimated": False},
        ("hotel", "p2"): {"mode": "transit", "duration_min": 30, "distance_km": 8.0,
                           "source": "tencent", "estimated": False},
        ("p2", "hotel"): {"mode": "transit", "duration_min": 30, "distance_km": 8.0,
                           "source": "tencent", "estimated": False},
        ("p1", "p2"): {"mode": "transit", "duration_min": 15, "distance_km": 4.0,
                        "source": "tencent", "estimated": False},
        ("p2", "p1"): {"mode": "transit", "duration_min": 15, "distance_km": 4.0,
                        "source": "tencent", "estimated": False},
    }
    day = build_day(spots, start_time="13:30", matrix=matrix,
                    start_anchor=anchor, end_anchor=anchor)
    spot_items = [it for it in day["items"] if it.get("kind", "spot") == "spot"]
    # 最优闭环顺序：酒店→p1(10)→p2(15)→酒店(30) = 55，比先 p2 再 p1 的 70 短
    assert [it["poi_id"] for it in spot_items] == ["p1", "p2"]
    assert spot_items[0]["travel_mode"] == "地铁/公交（腾讯路线）"
    assert spot_items[0]["travel_min"] == 10
    assert spot_items[0]["arrive"] == "13:40"
    assert day["return_leg"]["travel_min"] == 30
    assert day["return_leg"]["arrive"] == day["end_time"]
    assert day["total_travel_min"] == 55  # 10 + 15 + 30
    assert day["start_anchor"]["name"] == "测试酒店"
    assert day["end_anchor"]["name"] == "测试酒店"

    lodgings = [
        {"poi_id": "far", "name": "远酒店", "lat": 22.70, "lng": 114.30, "verified": True},
        {"poi_id": "near", "name": "近酒店", "lat": 22.541, "lng": 114.051, "verified": True},
        {"poi_id": "bad", "name": "未核实", "lat": 22.54, "lng": 114.05, "verified": False},
    ]
    chosen = choose_lodging(lodgings, spots)
    assert chosen["poi_id"] == "near"


def test_matrix_skips_far_pairs_and_walk_fallback_only_near():
    from app.solver import matrix as matrix_mod

    # 1) 超过 25km：不调接口，直接估算
    far = [{"poi_id": "a", "lat": 29.65, "lng": 91.13},
           {"poi_id": "b", "lat": 29.95, "lng": 91.13}]
    calls = []

    def ok_fetcher(mode, a, b):
        calls.append((mode, a["poi_id"], b["poi_id"]))
        return {"mode": mode, "duration_min": 20, "distance_km": 5.0, "source": "tencent"}

    m_far = matrix_mod.build_travel_matrix(
        far, mode="transit", cache_path=None, min_interval=0,
        fetcher=ok_fetcher, sleeper=lambda s: None,
    )
    assert calls == []
    assert m_far[("a", "b")]["estimated"] is True and m_far[("a", "b")]["source"] == "estimate"

    # 2) 10km 左右：公交失败不再步行兜底（步行只给 <=3km）
    mid = [{"poi_id": "a", "lat": 29.65, "lng": 91.13},
           {"poi_id": "b", "lat": 29.74, "lng": 91.13}]

    def broken(mode, a, b):
        calls.append((mode, a["poi_id"], b["poi_id"]))
        raise RuntimeError("route timeout")

    calls.clear()
    m_mid = matrix_mod.build_travel_matrix(
        mid, mode="transit", cache_path=None, min_interval=0,
        fetcher=broken, retries=0, sleeper=lambda s: None,
    )
    assert [c[0] for c in calls] == ["transit"]
    assert m_mid[("a", "b")]["estimated"] is True

    # 3) 1km 左右：公交失败才试步行
    near = [{"poi_id": "a", "lat": 22.540, "lng": 114.050},
            {"poi_id": "b", "lat": 22.548, "lng": 114.050}]
    calls.clear()
    m_near = matrix_mod.build_travel_matrix(
        near, mode="transit", cache_path=None, min_interval=0,
        fetcher=broken, retries=0, sleeper=lambda s: None,
    )
    assert [c[0] for c in calls] == ["transit", "walk"]
    assert m_near[("a", "b")]["estimated"] is True


def test_matrix_deadline_and_estimate_cache(tmp_path):
    from app.solver import matrix as matrix_mod

    spots = [{"poi_id": "a", "lat": 22.540, "lng": 114.050},
             {"poi_id": "b", "lat": 22.545, "lng": 114.055}]
    calls = []

    def fetcher(mode, a, b):
        calls.append((mode, a["poi_id"], b["poi_id"]))
        raise RuntimeError("slow")

    cache = tmp_path / "rc.sqlite"
    # deadline 已过：任何接口都不调，直接估算
    m = matrix_mod.build_travel_matrix(
        spots, mode="transit", cache_path=cache, min_interval=0,
        fetcher=fetcher, retries=0, sleeper=lambda s: None,
        clock=lambda: 100.0, deadline=99.0,
    )
    assert calls == [] and m[("a", "b")]["estimated"] is True
    # 估算已缓存（短 TTL）：再跑同一对不会调接口
    m2 = matrix_mod.build_travel_matrix(
        spots, mode="transit", cache_path=cache, min_interval=0,
        fetcher=fetcher, retries=0, sleeper=lambda s: None,
    )
    assert calls == [] and m2[("a", "b")]["estimated"] is True


def test_build_day_no_evening_with_lodging_anchor_keeps_return_last():
    """带娃/带爸妈 + 住宿锚点：回住宿永远最后，不再在最后补 19:00 晚餐占位。"""
    spots = [_spot("p1", 114.05, category="公园")]
    anchor = {"poi_id": "hotel", "name": "测试酒店", "address": "地址", "lat": 22.55, "lng": 114.06}
    day = build_day(spots, start_time="09:30", no_evening=True, end_anchor=anchor)
    assert day["return_leg"] is not None
    assert [it.get("kind", "spot") for it in day["items"]] == ["spot"]
    assert day["end_time"] == day["return_leg"]["arrive"]
    assert day["end_anchor"]["poi_id"] == "hotel"
    assert not any(it.get("name") == "晚餐" for it in day["items"])
