import copy
import json

import pytest

from app.solver.map_data import build_itinerary_map


def _point(poi_id: str, lat: float, lng: float) -> dict:
    return {"poi_id": poi_id, "name": f"名称-{poi_id}", "lat": lat, "lng": lng}


def _fixture() -> tuple[dict, dict, dict]:
    points = {
        "s1": _point("s1", 22.54, 114.05),
        "s2": _point("s2", 22.55, 114.06),
        "s3": _point("s3", 22.56, 114.07),
        "hotel_1": {**_point("hotel_1", 22.545, 114.055), "name": "海边的秘密酒店", "address": "保密路 1 号"},
    }
    itinerary = {
        "days": [
            {
                "day": 1,
                "items": [
                    {"kind": "spot", "poi_id": "s1", "name": "景点一"},
                    {"kind": "lunch", "name": "午餐"},
                    {"kind": "spot", "poi_id": "s2", "name": "景点二"},
                    {"kind": "spot", "poi_id": "s2", "name": "景点二", "segment": "continue"},
                    {"kind": "dinner", "name": "晚餐"},
                ],
                "start_anchor": None,
                "end_anchor": {"poi_id": "hotel_1", "name": "海边的秘密酒店", "address": "保密路 1 号"},
                "return_leg": {"mode": "transit"},
            },
            {
                "day": 2,
                "items": [{"kind": "spot", "poi_id": "s3", "name": "景点三"}],
                "start_anchor": {"poi_id": "hotel_1", "name": "海边的秘密酒店", "address": "保密路 1 号"},
                "end_anchor": None,
                "return_leg": None,
            },
        ]
    }
    matrix = {
        ("s1", "s2"): {"mode": "transit", "distance_km": 5.0, "duration_min": 20, "source": "tencent", "estimated": False},
        ("s2", "hotel_1"): {"mode": "transit", "distance_km": 6.0, "duration_min": 25, "source": "tencent", "estimated": False},
        ("hotel_1", "s3"): {"mode": "walk", "distance_km": 0.8, "duration_min": 11, "source": "tencent", "estimated": False},
    }
    return itinerary, points, matrix


def _fake_geometry(calls: list) -> callable:
    def fetch(mode: str, from_point: dict, to_point: dict) -> dict:
        calls.append((mode, from_point, to_point))
        return {
            "mode": mode,
            "duration_min": 9,
            "distance_km": 1.2,
            "source": "tencent",
            "polyline": [
                [from_point["lat"], from_point["lng"]],
                [to_point["lat"], to_point["lng"]],
            ],
        }

    return fetch


def test_build_itinerary_map_follows_final_day_order_with_real_geometry():
    itinerary, points, matrix = _fixture()
    before = copy.deepcopy(itinerary)
    calls: list = []

    result = build_itinerary_map(
        itinerary, points_by_id=points, matrix=matrix, fetcher=_fake_geometry(calls)
    )

    assert result["status"] == "ready"
    assert itinerary == before
    assert [p["id"] for p in result["places"]] == [
        "d0-s0", "d0-s2", "d0-end", "d1-s0", "d1-start",
    ]
    assert [(p["day_index"], p["kind"], p["item_index"]) for p in result["places"]] == [
        (0, "spot", 0), (0, "spot", 2), (0, "lodging", None),
        (1, "spot", 0), (1, "lodging", None),
    ]
    assert [p["name"] for p in result["places"] if p["kind"] == "lodging"] == ["住宿", "住宿"]
    # 酒店名和地址只用于取坐标，不应被带进地图结果（也不会随分享页泄出）。
    serialised = json.dumps(result, ensure_ascii=False)
    assert "海边的秘密酒店" not in serialised and "保密路" not in serialised

    assert [
        (leg["id"], leg["day_index"], leg["kind"], leg["from_place_id"], leg["to_place_id"], leg["to_item_index"], leg["mode"])
        for leg in result["legs"]
    ] == [
        ("d0-l0", 0, "between", "d0-s0", "d0-s2", 2, "transit"),
        ("d0-l1", 0, "return", "d0-s2", "d0-end", None, "transit"),
        ("d1-l2", 1, "start", "d1-start", "d1-s0", 0, "walk"),
    ]
    # 最终本次规划的耗时/距离优先于 matrix 中当时排程用的值。
    assert all(leg["duration_min"] == 9 and leg["distance_km"] == 1.2 for leg in result["legs"])
    assert result["legs"][0]["polyline"] == [[22.54, 114.05], [22.55, 114.06]]
    assert [call[0] for call in calls] == ["transit", "transit", "walk"]
    assert calls[2][1] == {"lat": 22.545, "lng": 114.055}
    assert calls[2][2] == {"lat": 22.56, "lng": 114.07}


def test_build_itinerary_map_allows_open_last_day_without_return_leg():
    itinerary, points, matrix = _fixture()
    itinerary = copy.deepcopy(itinerary)
    itinerary["days"] = itinerary["days"][1:]
    result = build_itinerary_map(
        itinerary, points_by_id=points, matrix=matrix, fetcher=_fake_geometry([])
    )
    assert result["status"] == "ready"
    assert [leg["kind"] for leg in result["legs"]] == ["start"]
    assert {place["id"] for place in result["places"]} == {"d0-s0", "d0-start"}


@pytest.mark.parametrize("case", ["estimated", "missing_leg", "bad_polyline", "service_error", "no_matrix"])
def test_build_itinerary_map_degrades_as_a_whole_when_any_real_leg_is_missing(case):
    itinerary, points, matrix = _fixture()
    calls: list = []
    fetcher = _fake_geometry(calls)

    if case == "estimated":
        matrix[("s1", "s2")] = {**matrix[("s1", "s2")], "source": "estimate", "estimated": True}
    elif case == "missing_leg":
        matrix.pop(("s2", "hotel_1"))
    elif case == "bad_polyline":
        fetcher = lambda *_: {"mode": "transit", "duration_min": 9, "distance_km": 1, "polyline": [[22.54, 114.05]]}
    elif case == "service_error":
        def fetcher(*_):
            raise RuntimeError("腾讯接口暂时不可用")
    elif case == "no_matrix":
        matrix = {}

    result = build_itinerary_map(itinerary, points_by_id=points, matrix=matrix, fetcher=fetcher)

    assert result["status"] == "unavailable"
    assert result["places"] == [] and result["legs"] == []
    assert result["provider"] == "tencent" and result["coordinate_system"] == "gcj-02"
def test_build_itinerary_map_rejects_missing_verified_spot_coordinates():
    itinerary, points, matrix = _fixture()
    points.pop("s2")
    result = build_itinerary_map(
        itinerary, points_by_id=points, matrix=matrix, fetcher=_fake_geometry([])
    )
    assert result["status"] == "unavailable"
