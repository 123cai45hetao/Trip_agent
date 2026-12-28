"""P6 清单式编辑内核（app/agent/editing.py）单测：离线、确定性、不调真实外部接口。"""
import pytest

from app.agent import editing
from app.agent.editing import EditError
from app.solver.route import build_day

NAMES = {"A": "A点", "B": "B点", "C": "C点", "D": "D点", "E": "E点", "F": "F点"}
CATS = {"A": "风景名胜", "B": "博物馆", "C": "公园", "D": "风景名胜", "E": "历史街区", "F": "公园"}


def _cand(pid, *, verified=True, lat=None, lng=None):
    idx = ord(pid) - ord("A")
    name = NAMES.get(pid, f"{pid}点")
    return {
        "poi_id": pid, "name": name, "verified": verified,
        "lat": 30.20 + idx * 0.01 if lat is None else lat,
        "lng": 120.10 + idx * 0.01 if lng is None else lng,
        "category": CATS.get(pid, "公园"), "tags": ["自然"], "best_for": ["solo"],
        "activities": [f"{name}逛一逛", "拍照"], "evidence_ids": [f"ev_{pid}"],
    }


def _fake_matrix(points, mode="transit"):
    out = {}
    for i, a in enumerate(points):
        for j, b in enumerate(points):
            if i != j:
                out[(a["poi_id"], b["poi_id"])] = {
                    "mode": "transit", "duration_min": 10, "distance_km": 1.5,
                    "source": "tencent", "estimated": False,
                }
    return out


def _fake_geom(mode, a, b):
    return {"polyline": [[a["lat"], a["lng"]], [b["lat"], b["lng"]]],
            "duration_min": 10, "distance_km": 1.5}


def _slow_matrix(points, mode="transit"):
    out = {}
    for i, a in enumerate(points):
        for j, b in enumerate(points):
            if i != j:
                out[(a["poi_id"], b["poi_id"])] = {
                    "mode": "transit", "duration_min": 200, "distance_km": 20.0,
                    "source": "tencent", "estimated": False,
                }
    return out


def _spot(pid, matrix_builder, rank):
    c = _cand(pid)
    return {"poi_id": pid, "name": c["name"], "lng": c["lng"], "lat": c["lat"],
            "category": c["category"], "reason": f"{c['name']}值得去",
            "evidence_ids": [f"ev_{pid}"], "selection_rank": rank}


def _make_state(matrix_builder=_fake_matrix):
    candidates = [_cand(p) for p in "ABCDEF"]
    lodging = {"poi_id": "L", "name": "测试酒店", "address": "addr", "lat": 30.205, "lng": 120.105,
               "verified": True}
    evidence = [{"ev_id": f"ev_{p}", "title": f"{NAMES[p]}攻略", "url": f"https://e.com/{p}",
                 "snippet": "x", "source_type": "web", "publish_date": "2026-12-01",
                 "fetched_at": "2026-12-27", "is_stale": False} for p in "ABCDEF"]
    picks = [{"poi_id": p, "reason": f"{NAMES[p]}值得去", "evidence_ids": [f"ev_{p}"]} for p in "ABCDE"]
    spots1 = [_spot(p, matrix_builder, i) for i, p in enumerate("ABC")]
    spots2 = [_spot(p, matrix_builder, i) for i, p in enumerate("DE")]
    day1 = {"day": 1, "date": "2026-12-30",
            **build_day(spots1, matrix=matrix_builder(spots1 + [lodging]), end_anchor=lodging)}
    day2 = {"day": 2, "date": "2026-12-31",
            **build_day(spots2, matrix=matrix_builder(spots2 + [lodging]),
                        start_anchor=lodging, end_anchor=lodging)}
    return {
        "constraints": {"city": "杭州", "days": 2, "start_date": "2026-12-30",
                        "budget_total": 3000, "party": "solo"},
        "candidates": candidates, "lodgings": [lodging], "evidence": evidence,
        "selected": {"picks": picks},
        "itinerary": {"days": [day1, day2], "lodging": {"poi_id": "L", "name": "测试酒店",
                                                         "address": "addr"},
                      "assumptions": [], "totals": {}, "map": {}},
        "excluded_pois": [], "locks": [],
    }


def _apply(state, payload, matrix_builder=_fake_matrix, geometry_fetcher=_fake_geom):
    out = editing.apply_edit(state, payload, matrix_builder=matrix_builder,
                             geometry_fetcher=geometry_fetcher)
    return {**state, **out}, out


def _day_spots(state, day_no):
    day = state["itinerary"]["days"][day_no - 1]
    return [it["poi_id"] for it in day["items"]
            if it.get("kind", "spot") == "spot" and it.get("segment") != "continue"]


def _pick_ids(state):
    return [p["poi_id"] for p in state["selected"]["picks"]]


# ---------------- 校验与锁 ----------------

def test_bad_op_and_no_trip():
    with pytest.raises(EditError) as ei:
        editing.apply_edit({}, {"op": "lock", "poi_id": "A"})
    assert ei.value.code == "edit_no_trip"
    state = _make_state()
    with pytest.raises(EditError) as ei2:
        editing.apply_edit(state, {"op": "explode"})
    assert ei2.value.code == "edit_bad_op"


def test_lock_and_unlock_fixed_day():
    state = _make_state()
    s2, out = _apply(state, {"op": "lock", "poi_id": "B"})
    assert out["locks"] == [{"poi_id": "B", "name": "B点", "day": 1}]
    assert "锁定在第 1 天" in out["reply"]
    # 锁定不改行程顺序与时间轴
    assert _day_spots(s2, 1) == ["A", "B", "C"]
    # 只能锁在当前所在天
    with pytest.raises(EditError) as ei:
        editing.apply_edit(state, {"op": "lock", "poi_id": "B", "day": 2})
    assert ei.value.code == "edit_bad_op"
    # 重复锁幂等；解锁后可再锁
    s3, out3 = _apply(s2, {"op": "lock", "poi_id": "B"})
    assert out3["locks"] == [{"poi_id": "B", "name": "B点", "day": 1}]
    s4, out4 = _apply(s3, {"op": "unlock", "poi_id": "B"})
    assert out4["locks"] == [] and "解锁" in out4["reply"]
    with pytest.raises(EditError) as ei2:
        editing.apply_edit(state, {"op": "lock", "poi_id": "NOPE"})
    assert ei2.value.code == "edit_not_found"


# ---------------- 删除 ----------------

def test_remove_rebuilds_day_keeps_order_and_updates_derived():
    state = _make_state()
    s2, out = _apply(state, {"op": "remove", "poi_id": "B"})
    assert _day_spots(s2, 1) == ["A", "C"]           # 保留用户顺序，不重排
    assert _day_spots(s2, 2) == ["D", "E"]           # 另一天不动
    assert "B" not in _pick_ids(s2)
    assert "B" in s2["excluded_pois"]
    assert all(c["ev_id"] != "ev_B" for c in out["citations"])
    assert out["itinerary"]["totals"]["spot_count"] == 4
    assert "已删除" in out["reply"]
    # 预算重算：spot_count 少了但餐饮/交通仍在
    assert any(i["category"] == "餐饮" for i in out["budget"]["items"])


def test_remove_locked_is_rejected_and_unknown_fails():
    state = _make_state()
    s2, _ = _apply(state, {"op": "lock", "poi_id": "A"})
    with pytest.raises(EditError) as ei:
        editing.apply_edit(s2, {"op": "remove", "poi_id": "A"}, matrix_builder=_fake_matrix,
                           geometry_fetcher=_fake_geom)
    assert ei.value.code == "edit_locked" and "先解锁" in ei.value.message
    with pytest.raises(EditError) as ei2:
        editing.apply_edit(state, {"op": "remove", "poi_id": "F"})
    assert ei2.value.code == "edit_not_found"


def test_remove_all_spots_of_a_day_is_allowed():
    state = _make_state()
    s2, _ = _apply(state, {"op": "remove", "poi_id": "D"})
    s3, out = _apply(s2, {"op": "remove", "poi_id": "E"})
    assert _day_spots(s3, 2) == []
    assert s3["itinerary"]["totals"]["spot_count"] == 3
    assert "已删除" in out["reply"]


# ---------------- 添加 ----------------

def test_add_at_position_keeps_user_order_and_syncs_pick():
    state = _make_state()
    s2, out = _apply(state, {"op": "add", "poi_id": "F", "day": 1, "position": 1})
    assert _day_spots(s2, 1) == ["A", "F", "B", "C"]  # 插在 A 与 B 之间，不重排
    pick = s2["selected"]["picks"][-1]
    assert pick["poi_id"] == "F" and pick["evidence_ids"] == ["ev_F"]
    assert 5 <= len(pick["reason"]) <= 40
    sp = s2["itinerary"]["days"][0]["items"]
    f_item = next(it for it in sp if it.get("poi_id") == "F")
    assert f_item["reason"] == pick["reason"]
    assert any(c["ev_id"] == "ev_F" for c in out["citations"])
    assert "加到第 1 天" in out["reply"]


def test_add_default_appends_and_validates_pool():
    state = _make_state()
    s2, _ = _apply(state, {"op": "add", "poi_id": "F", "day": 2})
    assert _day_spots(s2, 2) == ["D", "E", "F"]  # 不传位置 = 加到当天末尾
    with pytest.raises(EditError) as ei:
        editing.apply_edit(s2, {"op": "add", "poi_id": "F", "day": 1})
    assert ei.value.code == "edit_already_in"
    with pytest.raises(EditError) as ei2:
        editing.apply_edit(state, {"op": "add", "poi_id": "NOPE", "day": 1})
    assert ei2.value.code == "edit_not_in_pool"
    with pytest.raises(EditError) as ei3:
        editing.apply_edit(state, {"op": "add", "poi_id": "F", "day": 3})
    assert ei3.value.code == "edit_bad_op"
    # 被排除过的点不能再加
    excluded = {**state, "excluded_pois": ["F"]}
    with pytest.raises(EditError) as ei4:
        editing.apply_edit(excluded, {"op": "add", "poi_id": "F", "day": 1})
    assert ei4.value.code == "edit_not_in_pool"
    # 未核实/不在 candidates 的点不能加
    unverified = {**state, "candidates": state["candidates"] + [_cand("G", verified=False)]}
    with pytest.raises(EditError) as ei5:
        editing.apply_edit(unverified, {"op": "add", "poi_id": "G", "day": 1})
    assert ei5.value.code == "edit_not_in_pool"


# ---------------- 移动 ----------------

def test_move_spot_across_days_and_inside_day():
    state = _make_state()
    s2, out = _apply(state, {"op": "move", "poi_id": "A", "day": 2, "position": 1})
    assert _day_spots(s2, 1) == ["B", "C"]
    assert _day_spots(s2, 2) == ["D", "A", "E"]
    assert "移到第 2 天" in out["reply"]
    # 同一天内调整顺序
    s3, _ = _apply(state, {"op": "move", "poi_id": "C", "day": 1, "position": 0})
    assert _day_spots(s3, 1) == ["C", "A", "B"]
    assert _day_spots(s3, 2) == ["D", "E"]
    # 锁定的不能移动
    s_locked, _ = _apply(state, {"op": "lock", "poi_id": "A"})
    with pytest.raises(EditError) as ei:
        editing.apply_edit(s_locked, {"op": "move", "poi_id": "A", "day": 2, "position": 0},
                           matrix_builder=_fake_matrix, geometry_fetcher=_fake_geom)
    assert ei.value.code == "edit_locked"


# ---------------- 优化路线 ----------------

def _route_state():
    """单天 3 个点：手动顺序 P1,P2,P3 很差；优化后应为 P1,P3,P2。"""
    cands = []
    coords = {"P1": (30.20, 120.10), "P2": (30.30, 120.30), "P3": (30.20, 120.11)}
    for pid, (lat, lng) in coords.items():
        cands.append({"poi_id": pid, "name": pid, "verified": True, "lat": lat, "lng": lng,
                      "category": "风景名胜", "tags": [], "best_for": [],
                      "activities": ["逛"], "evidence_ids": [f"ev_{pid}"]})

    def matrix_builder(points, mode="transit"):
        dur = {frozenset(("P1", "P2")): 50, frozenset(("P2", "P3")): 30,
               frozenset(("P1", "P3")): 1}
        out = {}
        for i, a in enumerate(points):
            for j, b in enumerate(points):
                if i == j:
                    continue
                key = frozenset((a["poi_id"], b["poi_id"]))
                out[(a["poi_id"], b["poi_id"])] = {
                    "mode": "transit", "duration_min": dur.get(key, 5), "distance_km": 1.0,
                    "source": "tencent", "estimated": False}
        return out

    spots = [{"poi_id": pid, "name": pid, "lng": lng, "lat": lat, "category": "风景名胜",
              "reason": "逛", "evidence_ids": [f"ev_{pid}"], "selection_rank": i}
             for i, (pid, (lat, lng)) in enumerate(coords.items())]
    day = {"day": 1, "date": "2026-12-30",
           **build_day(spots, matrix=matrix_builder(spots), fixed_order=True)}
    state = {
        "constraints": {"city": "杭州", "days": 1, "start_date": "2026-12-30",
                        "budget_total": 2000, "party": "solo"},
        "candidates": cands,
        "lodgings": [],
        "evidence": [{"ev_id": f"ev_{p}", "title": p, "url": f"https://e.com/{p}", "snippet": "",
                      "source_type": "web", "publish_date": "2026-12-01",
                      "fetched_at": "2026-12-27", "is_stale": False} for p in coords],
        "selected": {"picks": [{"poi_id": p, "reason": "逛", "evidence_ids": [f"ev_{p}"]} for p in coords]},
        "itinerary": {"days": [day], "assumptions": [], "totals": {}, "map": {}},
        "excluded_pois": [], "locks": [],
    }
    return state, matrix_builder


def test_optimize_day_reorders_only_that_day():
    state, matrix_builder = _route_state()
    assert _day_spots(state, 1) == ["P1", "P2", "P3"]       # 初始为手工顺序
    manual_min = state["itinerary"]["days"][0]["total_travel_min"]
    s2, out = _apply(state, {"op": "optimize_day", "day": 1}, matrix_builder=matrix_builder)
    assert _day_spots(s2, 1) == ["P1", "P3", "P2"]          # 优化后更短
    assert s2["itinerary"]["days"][0]["total_travel_min"] < manual_min
    assert "优化" in out["reply"]
    # 只有一个点的天：直接提示不用优化，不改行程
    s3, out3 = _apply(s2, {"op": "optimize_day", "day": 1}, matrix_builder=matrix_builder)
    assert "不用优化" not in out3["reply"]  # 3 个点仍会优化；这里只确认可重复调用不报错
    assert len(_day_spots(s3, 1)) == 3


def test_optimize_single_spot_day_says_no_need():
    state = _make_state()
    s2, _ = _apply(state, {"op": "remove", "poi_id": "D"})
    s3, out = _apply(s2, {"op": "optimize_day", "day": 2})
    assert "不用优化" in out["reply"]
    assert _day_spots(s3, 2) == ["E"]


# ---------------- 时间从宽与地图 ----------------

def test_edits_do_not_block_on_long_timeline():
    """时间从宽：即使连线后排到 23:00 之后，添加/移动仍然成功（不产生诊断/不拒绝）。"""
    state = _make_state(matrix_builder=_slow_matrix)
    s2, out = _apply(state, {"op": "add", "poi_id": "F", "day": 1, "position": 1},
                     matrix_builder=_slow_matrix)
    assert _day_spots(s2, 1) == ["A", "F", "B", "C"]
    assert out["reply"] and "已把" in out["reply"]
    day = out["itinerary"]["days"][0]
    assert day["total_travel_min"] > 180
    assert "diagnostics" not in out


def test_map_rebuilt_ready_with_geometry_and_cached_days():
    state = _make_state()
    s2, out = _apply(state, {"op": "add", "poi_id": "F", "day": 1, "position": 1})
    mp = out["itinerary"]["map"]
    assert mp["status"] == "ready"
    assert mp["legs"] and mp["places"]
    # 地图上的景点包含新加的点
    names = {p["name"] for p in mp["places"]}
    assert "F点" in names


# ---------------- 可添加候选 ----------------

def test_edit_options_lists_only_available_verified_candidates():
    state = _make_state()
    state["candidates"].append(_cand("G", verified=False))
    state["excluded_pois"] = ["E"]
    opts = editing.edit_options(state)
    ids = [c["poi_id"] for c in opts["candidates"]]
    assert ids == ["F"]                      # 在行程里的 A-D、未核实的 G、被排除的 E 都不出现
    assert opts["locks"] == []
    assert opts["candidates"][0]["desc"]


# ---------------- 手填预算（门票 / 住宿） ----------------

def _budget_item(budget, category):
    return next(i for i in budget["items"] if i["category"] == category)


def test_set_cost_ticket_and_lodging_and_remove_clears_ticket():
    state = _make_state()
    s0, out0 = _apply(state, {"op": "set_cost", "kind": "ticket", "poi_id": "A", "amount": 50})
    assert out0["manual_costs"] == {"tickets": {"A": 50}}
    ticket = _budget_item(out0["budget"], "门票")
    assert ticket["amount"] == 50 and "您已填写的" in ticket["note"]
    meals = _budget_item(out0["budget"], "餐饮")["amount"]
    transit = _budget_item(out0["budget"], "市内交通")["amount"]
    assert out0["budget"]["estimated_total"] == meals + transit + 50
    assert any("价格未核实，未计入估算" in w for w in out0["budget"]["warnings"])
    assert not any("您已填写的项目" in w for w in out0["budget"]["warnings"])

    # 再填一个：按行程里的景点累加
    s1, out1 = _apply(s0, {"op": "set_cost", "kind": "ticket", "poi_id": "B", "amount": 30})
    assert _budget_item(out1["budget"], "门票")["amount"] == 80
    assert out1["manual_costs"]["tickets"] == {"A": 50, "B": 30}

    # 重复填同一个点 = 改金额，不累加
    s2, out2 = _apply(s1, {"op": "set_cost", "kind": "ticket", "poi_id": "A", "amount": 20})
    assert _budget_item(out2["budget"], "门票")["amount"] == 50

    # 删点自动去掉该点门票
    s3, out3 = _apply(s2, {"op": "remove", "poi_id": "A"})
    assert "A" not in out3["manual_costs"]["tickets"]
    assert _budget_item(out3["budget"], "门票")["amount"] == 30
    assert out3["manual_costs"]["tickets"] == {"B": 30}

    # 清空门票 → 回到未填（金额 None）
    s4, out4 = _apply(s3, {"op": "set_cost", "kind": "ticket", "poi_id": "B", "amount": None})
    assert out4["manual_costs"]["tickets"] == {}
    assert _budget_item(out4["budget"], "门票")["amount"] is None

    # 住宿：一次付清总价，不乘晚数；清空
    s5, out5 = _apply(state, {"op": "set_cost", "kind": "lodging", "amount": 800})
    lodging = _budget_item(out5["budget"], "住宿")
    assert lodging["amount"] == 800 and "您已填写的" in lodging["note"] and "不乘晚数" in lodging["note"]
    assert out5["manual_costs"]["lodging"] == 800
    s6, out6 = _apply(s5, {"op": "set_cost", "kind": "lodging", "amount": None})
    assert "lodging" not in out6["manual_costs"]
    assert _budget_item(out6["budget"], "住宿")["amount"] is None


def test_set_cost_validation():
    state = _make_state()
    for payload, code in [
        ({"op": "set_cost", "kind": "ticket", "poi_id": "NOPE", "amount": 10}, "edit_not_found"),
        ({"op": "set_cost", "kind": "ticket", "poi_id": "A", "amount": -1}, "edit_bad_op"),
        ({"op": "set_cost", "kind": "ticket", "poi_id": "A", "amount": "abc"}, "edit_bad_op"),
        ({"op": "set_cost", "kind": "ticket", "poi_id": "A", "amount": True}, "edit_bad_op"),
        ({"op": "set_cost", "kind": "snack", "amount": 10}, "edit_bad_op"),
    ]:
        with pytest.raises(EditError) as ei:
            editing.apply_edit(state, payload)
        assert ei.value.code == code
    # 0 元（免费）是合法填写
    _, out = _apply(state, {"op": "set_cost", "kind": "ticket", "poi_id": "A", "amount": 0})
    assert out["manual_costs"]["tickets"]["A"] == 0
    assert _budget_item(out["budget"], "门票")["amount"] == 0


# ---------------- 自己的酒店 ----------------

def _hotel_searcher(name="西湖边酒店"):
    hotels = {
        "西湖边酒店": [{"poi_id": "H1", "name": "西湖边酒店", "address": "南山路 1 号",
                    "category": "住宿服务:酒店", "district": "西湖区",
                    "lat": 30.245, "lng": 120.155}],
        "只有饭馆": [{"poi_id": "R1", "name": "西湖边酒店", "address": "南山路 1 号",
                   "category": "餐饮服务:中餐厅", "district": "西湖区",
                   "lat": 30.245, "lng": 120.155}],
    }

    def search(city, keyword, limit=5):
        assert city == "杭州"
        return hotels.get(keyword, [])

    return search


def test_set_hotel_verifies_and_rebuilds_anchors():
    state = _make_state()
    out = editing.apply_edit(
        state, {"op": "set_hotel", "name": "西湖边酒店", "amount": 800},
        matrix_builder=_fake_matrix, geometry_fetcher=_fake_geom,
        poi_searcher=_hotel_searcher(),
    )
    s2 = {**state, **out}
    assert out["itinerary"]["lodging"]["poi_id"] == "H1"
    assert out["itinerary"]["lodging"]["name"] == "西湖边酒店"
    hotel = next(x for x in out["lodgings"] if x["poi_id"] == "H1")
    assert hotel["lat"] == 30.245 and hotel["lng"] == 120.155 and hotel["verified"] is True
    day1, day2 = out["itinerary"]["days"]
    assert day1["start_anchor"] is None
    assert day1["end_anchor"]["poi_id"] == "H1" and day1["return_leg"] is not None
    assert day2["start_anchor"]["poi_id"] == "H1" and day2["end_anchor"] is None
    # 景点顺序保留，不重排
    assert _day_spots(s2, 1) == ["A", "B", "C"]
    assert _day_spots(s2, 2) == ["D", "E"]
    # 预算：住宿按填的 800 计入；manual_costs.lodging 同步
    assert out["manual_costs"]["lodging"] == 800
    assert _budget_item(out["budget"], "住宿")["amount"] == 800
    assert out["itinerary"]["map"]["status"] == "ready"
    assert "设为住宿" in out["reply"] and "西湖边酒店" in out["reply"]
    # 原住宿仍在可选列表里，但锚点已换
    assert any(x["poi_id"] == "L" for x in out["lodgings"])


def test_set_hotel_not_found_and_unavailable_do_not_change_trip():
    state = _make_state()
    for payload, code, needle in [
        ({"op": "set_hotel", "name": "不存在的民宿"}, "edit_hotel_not_found", "没在腾讯地图上核实到"),
        ({"op": "set_hotel", "name": "只有饭馆"}, "edit_hotel_not_found", "没在腾讯地图上核实到"),
        ({"op": "set_hotel", "name": ""}, "edit_bad_op", "不能为空"),
    ]:
        with pytest.raises(EditError) as ei:
            editing.apply_edit(state, payload, matrix_builder=_fake_matrix,
                               geometry_fetcher=_fake_geom, poi_searcher=_hotel_searcher())
        assert ei.value.code == code and needle in ei.value.message

    def quota_fail(city, keyword, limit=5):
        raise RuntimeError("腾讯地点搜索失败: status=121 quota")

    with pytest.raises(EditError) as ei2:
        editing.apply_edit(state, {"op": "set_hotel", "name": "西湖边酒店"},
                           matrix_builder=_fake_matrix, geometry_fetcher=_fake_geom,
                           poi_searcher=quota_fail)
    assert ei2.value.code == "edit_hotel_unavailable" and "额度" in ei2.value.message

    def rate_fail(city, keyword, limit=5):
        raise RuntimeError("腾讯地点搜索失败: status=120 频率限制")

    with pytest.raises(EditError) as ei3:
        editing.apply_edit(state, {"op": "set_hotel", "name": "西湖边酒店"},
                           matrix_builder=_fake_matrix, geometry_fetcher=_fake_geom,
                           poi_searcher=rate_fail)
    assert ei3.value.code == "edit_hotel_unavailable" and "频繁" in ei3.value.message


def test_set_hotel_keeps_existing_manual_lodging_when_amount_omitted():
    state = _make_state()
    s1, _ = _apply(state, {"op": "set_cost", "kind": "lodging", "amount": 500})
    out = editing.apply_edit(s1, {"op": "set_hotel", "name": "西湖边酒店"},
                             matrix_builder=_fake_matrix, geometry_fetcher=_fake_geom,
                             poi_searcher=_hotel_searcher())
    assert out["manual_costs"]["lodging"] == 500
    assert _budget_item(out["budget"], "住宿")["amount"] == 500


def test_edit_options_includes_manual_costs():
    state = _make_state()
    s1, _ = _apply(state, {"op": "set_cost", "kind": "lodging", "amount": 500})
    assert editing.edit_options(s1)["manual_costs"] == {"tickets": {}, "lodging": 500}


# ---------------- 锁定点与反馈重选（select / feedback 节点） ----------------

def _pick_state():
    cands = [_cand(p) for p in "ABCDEF"]
    picks = [{"poi_id": p, "reason": f"{NAMES[p]}值得去", "evidence_ids": [f"ev_{p}"]}
             for p in "ABCDEF"]
    return {
        "constraints": {"city": "杭州", "days": 2, "party": "solo"},
        "assumptions": [],
        "candidates": cands,
        "evidence": [{"ev_id": f"ev_{p}", "title": f"{NAMES[p]}攻略", "url": f"https://e.com/{p}",
                      "snippet": "x", "source_type": "web", "publish_date": "2026-12-01",
                      "fetched_at": "2026-12-27", "is_stale": False} for p in "ABCDEF"],
        "selected": {"picks": picks, "pick_target": 6},
        "excluded_pois": [],
        "locks": [],
        "reselect_count": 0,
    }


def test_feedback_huan_yi_pi_keeps_locked_and_never_excludes_locked():
    from app.agent import nodes

    state = _pick_state()
    state["locks"] = [{"poi_id": "A", "name": "A点", "day": 1}]
    state["messages"] = [{"role": "user", "content": "换一批"}]
    out = nodes.node_feedback(state)
    assert "A" not in out["excluded_pois"]
    assert set(out["excluded_pois"]) == {"B", "C", "D", "E", "F"}
    assert out["pick_target_override"] == 6      # 换一批不降目标，也不因锁点被抬高/压低

    # 点名不要锁定的点：仍然不能把它排除
    state2 = _pick_state()
    state2["locks"] = [{"poi_id": "A", "name": "A点", "day": 1}]
    state2["messages"] = [{"role": "user", "content": "不想去A点"}]
    out2 = nodes.node_feedback(state2)
    assert "A" not in out2["excluded_pois"]


def test_feedback_taisgan_target_never_below_locked_count():
    from app.agent import nodes

    state = _pick_state()
    state["selected"]["pick_target"] = 2
    state["locks"] = [{"poi_id": "A", "name": "A点", "day": 1},
                      {"poi_id": "B", "name": "B点", "day": 2}]
    state["messages"] = [{"role": "user", "content": "太赶了"}]
    out = nodes.node_feedback(state)
    assert out["pick_target_override"] == 2      # 2-1=1 但锁点有 2 个 → 下限 2


def test_select_target_covers_locks_and_keeps_locked_in_pool(monkeypatch):
    from app.agent import nodes

    seen = {}

    def fake_request(prompt, pool, ev, c, target, **kwargs):
        seen["target"] = target
        seen["required_ids"] = kwargs.get("required_ids")
        seen["pool_ids"] = [p["poi_id"] for p in pool]
        return {"picks": [{"poi_id": "A", "reason": "顺路可逛适合安排", "evidence_ids": ["ev_A"]},
                          {"poi_id": "B", "reason": "顺路可逛适合安排", "evidence_ids": ["ev_B"]}],
                "summary": "按锁定点先排。"}

    monkeypatch.setattr(nodes.selecting, "request_selection", fake_request)
    state = _pick_state()
    state["pick_target_override"] = 1
    state["locks"] = [{"poi_id": "A", "name": "A点", "day": 1},
                      {"poi_id": "B", "name": "B点", "day": 2}]
    state["excluded_pois"] = ["A"]               # 即使此前被排除过，锁点也要回到候选池
    out = nodes.node_select(state)
    assert seen["target"] == 2                   # 目标 1 被锁点数抬到 2
    assert "A" in seen["pool_ids"] and "B" in seen["pool_ids"]
    assert out["selected"]["pick_target"] == 2
    assert [p["poi_id"] for p in out["selected"]["picks"]] == ["A", "B"]


def test_select_validation_requires_locked_spot():
    from app.agent import selecting

    pool = [{"poi_id": "A", "name": "A点", "category": "公园", "evidence_ids": ["ev_A"]},
            {"poi_id": "B", "name": "B点", "category": "公园", "evidence_ids": ["ev_B"]}]
    data = {"picks": [{"poi_id": "B", "reason": "顺路可逛适合安排", "evidence_ids": ["ev_B"]}],
            "summary": "只选一个"}
    with pytest.raises(AssertionError) as ei:
        selecting.validate_selection(data, pool, [], {}, 1, required_ids=["A"])
    assert "锁定" in str(ei.value)
    data_ok = {**data, "picks": [{"poi_id": "A", "reason": "顺路可逛适合安排",
                                  "evidence_ids": ["ev_A"]}]}
    selecting.validate_selection(data_ok, pool, [], {}, 1, required_ids=["A"])
    # 模型修复也失败时兜底仍把锁点放最前
    fb = selecting.fallback_selection(pool, [], {}, 2, required_ids=["B"])
    assert [p["poi_id"] for p in fb["picks"]] == ["B", "A"]


def test_edits_ignore_evening_cutoff_for_family_trips():
    """解除开放时间限制：带娃/带爸妈的行程编辑也不再 19:00 截断，排多晚都照样排进去。"""
    state = _make_state(matrix_builder=_slow_matrix)
    state["constraints"] = {**state["constraints"], "party": "family_kids"}
    # 用很慢的矩阵重建基线：每个景点/每段路 200 分钟，09:30 开始必然远超 19:00
    s2, out = _apply(state, {"op": "add", "poi_id": "F", "day": 1, "position": 1},
                     matrix_builder=_slow_matrix)
    assert _day_spots(s2, 1) == ["A", "F", "B", "C"]
    day = out["itinerary"]["days"][0]
    assert day["unplaced"] == []
    assert "没排进" not in out["reply"]
    # 晚餐占位仍作为途中餐食，但不会再把人截断到 unplaced
    assert day["items"] and any(it.get("kind") == "dinner" for it in day["items"])
