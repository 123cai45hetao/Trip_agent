"""最终行程的真实地图数据。

地图只补在已经排好的行程上：地点坐标来自核验后的数据和住宿锚点，路线则
按最终日程中实际使用的点对重新取腾讯折线。任何一段不满足“真实路线”的
条件时整份地图降级，前端会明确显示路线示意，而不是把估算画成真实定位。
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from typing import Any

from app.providers import tencent_map

GeometryFetcher = Callable[[str, dict, dict], dict]
_ROUTE_MODES = frozenset({"transit", "walk", "drive", "bicycling"})


def _empty_map() -> dict:
    return {
        "provider": "tencent",
        "coordinate_system": "gcj-02",
        "status": "unavailable",
        "places": [],
        "legs": [],
    }


def _coord(point: object) -> tuple[float, float]:
    """取合法经纬度（GCJ-02），不接受越界或非数值坐标。"""
    if not isinstance(point, Mapping):
        raise ValueError("地点缺少坐标")
    lat, lng = point.get("lat"), point.get("lng")
    if isinstance(lat, bool) or isinstance(lng, bool):
        raise ValueError("地点坐标不是数值")
    try:
        lat_f, lng_f = float(lat), float(lng)
    except (TypeError, ValueError) as exc:
        raise ValueError("地点坐标不是数值") from exc
    if not (math.isfinite(lat_f) and math.isfinite(lng_f)):
        raise ValueError("地点坐标不是有限数值")
    if not (-90.0 <= lat_f <= 90.0 and -180.0 <= lng_f <= 180.0):
        raise ValueError("地点坐标越界")
    return round(lat_f, 6), round(lng_f, 6)


def _matrix_leg(matrix: Mapping[tuple[str, str], dict], from_id: str, to_id: str) -> dict:
    """找 matrix 中这组点的真实方案；估算或缺失一律不能拿来画真实路线。"""
    leg = matrix.get((from_id, to_id))
    if leg is None:
        leg = matrix.get((to_id, from_id))
    if not isinstance(leg, Mapping):
        raise ValueError("行程缺少该段真实交通")
    if leg.get("source") != "tencent" or leg.get("estimated") is not False:
        raise ValueError("该段交通是估算值")
    raw_mode = leg.get("mode")
    if raw_mode not in _ROUTE_MODES:
        raise ValueError("该段交通方式不可用于真实路线")
    return dict(leg)


def _normalise_polyline(raw: object) -> list[list[float]]:
    if not isinstance(raw, list) or len(raw) < 2:
        raise ValueError("折线数据不完整")
    points: list[list[float]] = []
    for pair in raw:
        if isinstance(pair, Mapping):
            lat, lng = _coord(pair)
        elif isinstance(pair, (list, tuple)) and len(pair) == 2:
            lat, lng = _coord({"lat": pair[0], "lng": pair[1]})
        else:
            raise ValueError("折线坐标格式错误")
        points.append([lat, lng])
    return points


def _normalise_geometry(raw: object, scheduled: Mapping[str, object]) -> tuple[list[list[float]], int, float]:
    """收口一次真实取路结果，时长/距离优先采用本次实际方案。"""
    if not isinstance(raw, Mapping):
        raise ValueError("路线服务没有返回数据")
    polyline = _normalise_polyline(raw.get("polyline"))
    try:
        duration = float(raw.get("duration_min", scheduled.get("duration_min")))
        distance = float(raw.get("distance_km", scheduled.get("distance_km")))
    except (TypeError, ValueError) as exc:
        raise ValueError("路线服务没有返回有效耗时") from exc
    if not (math.isfinite(duration) and duration > 0 and math.isfinite(distance) and distance >= 0):
        raise ValueError("路线服务返回的耗时或距离无效")
    return polyline, max(1, int(round(duration))), round(distance, 1)


def build_itinerary_map(
    itinerary: Mapping[str, Any],
    *,
    points_by_id: Mapping[str, Mapping[str, Any]],
    matrix: Mapping[tuple[str, str], dict],
    fetcher: GeometryFetcher | None = None,
) -> dict:
    """为最终行程生成 ``itinerary["map"]``。

    成功时返回 status=ready；坐标缺失、该段只有估算或任何一段取不到真实
    折线时返回 status=unavailable（空 places/legs）。不会修改入参。
    """
    base = _empty_map()
    days = itinerary.get("days") if isinstance(itinerary, Mapping) else None
    if not isinstance(days, list) or not days or not matrix:
        return base

    request_route: GeometryFetcher = fetcher or tencent_map.fetch_route_geometry
    places: list[dict] = []
    legs: list[dict] = []
    geometry_cache: dict[tuple[str, str, str], tuple[list[list[float]], int, float]] = {}

    try:
        for day_index, day in enumerate(days):
            if not isinstance(day, Mapping):
                raise ValueError("日程格式错误")
            heads: list[tuple[int, Mapping[str, Any]]] = []
            for item_index, item in enumerate(day.get("items") or []):
                if not isinstance(item, Mapping):
                    continue
                if item.get("kind") == "spot" and item.get("segment") != "continue":
                    heads.append((item_index, item))
            if not heads:
                continue

            spot_points: dict[int, tuple[str, dict, float, float]] = {}
            for item_index, item in heads:
                raw_id = item.get("poi_id")
                if not isinstance(raw_id, str) or not raw_id or raw_id not in points_by_id:
                    raise ValueError("景点缺少核验坐标")
                lat, lng = _coord(points_by_id[raw_id])
                place_id = f"d{day_index}-s{item_index}"
                spot_points[item_index] = (place_id, dict(item), lat, lng)
                places.append(
                    {
                        "id": place_id,
                        "kind": "spot",
                        "name": str(item.get("name") or "未命名地点"),
                        "lat": lat,
                        "lng": lng,
                        "day_index": day_index,
                        "item_index": item_index,
                    }
                )

            ordered = [(item_index, spot_points[item_index]) for item_index, _ in heads]

            def add_place(place_id: str, kind: str, point: Mapping[str, Any]) -> None:
                lat, lng = _coord(point)
                places.append(
                    {
                        "id": place_id,
                        "kind": kind,
                        # 酒店名和地址不进入地图数据，分享时无需再靠前端兜底。
                        "name": "住宿",
                        "lat": lat,
                        "lng": lng,
                        "day_index": day_index,
                        "item_index": None,
                    }
                )

            def anchor_source(raw_anchor: Mapping[str, Any]) -> tuple[str, Mapping[str, Any]]:
                """日程里的锚点只是脱敏摘要，坐标要从同一家住宿的完整记录取。"""
                anchor_id = str(raw_anchor.get("poi_id") or "")
                full_anchor = points_by_id.get(anchor_id)
                if not isinstance(full_anchor, Mapping):
                    raise ValueError("住宿锚点缺少完整坐标")
                return anchor_id, full_anchor

            def add_leg(
                kind: str,
                from_place: tuple[str, str, float, float],
                to_place: tuple[str, str, float, float],
                to_item_index: int | None,
            ) -> None:
                from_place_id, from_poi, from_lat, from_lng = from_place
                to_place_id, to_poi, to_lat, to_lng = to_place
                travel = _matrix_leg(matrix, from_poi, to_poi)
                raw_mode = str(travel["mode"])
                cache_key = (raw_mode, from_poi, to_poi)
                if cache_key not in geometry_cache:
                    raw = request_route(
                        raw_mode,
                        {"lat": from_lat, "lng": from_lng},
                        {"lat": to_lat, "lng": to_lng},
                    )
                    geometry_cache[cache_key] = _normalise_geometry(raw, travel)
                polyline, duration_min, distance_km = geometry_cache[cache_key]
                legs.append(
                    {
                        "id": f"d{day_index}-l{len(legs)}",
                        "day_index": day_index,
                        "kind": kind,
                        "from_place_id": from_place_id,
                        "to_place_id": to_place_id,
                        "to_item_index": to_item_index,
                        "mode": raw_mode,
                        "duration_min": duration_min,
                        "distance_km": distance_km,
                        "source": "tencent",
                        "polyline": [[lat, lng] for lat, lng in polyline],
                    }
                )

            start_anchor = day.get("start_anchor")
            first_item_index, first = ordered[0]
            if start_anchor is not None:
                start_poi_id, start_source = anchor_source(start_anchor)
                start_id = f"d{day_index}-start"
                add_place(start_id, "lodging", start_source)
                start_lat, start_lng = _coord(start_source)
                add_leg(
                    "start",
                    (start_id, start_poi_id, start_lat, start_lng),
                    (first[0], str(first[1].get("poi_id")), first[2], first[3]),
                    first_item_index,
                )

            for (_, previous), (current_item_index, current) in zip(ordered, ordered[1:]):
                add_leg(
                    "between",
                    (previous[0], str(previous[1].get("poi_id")), previous[2], previous[3]),
                    (current[0], str(current[1].get("poi_id")), current[2], current[3]),
                    current_item_index,
                )

            end_anchor = day.get("end_anchor")
            if day.get("return_leg") is not None and end_anchor is not None:
                end_poi_id, end_source = anchor_source(end_anchor)
                end_id = f"d{day_index}-end"
                add_place(end_id, "lodging", end_source)
                end_lat, end_lng = _coord(end_source)
                last = ordered[-1][1]
                add_leg(
                    "return",
                    (last[0], str(last[1].get("poi_id")), last[2], last[3]),
                    (end_id, end_poi_id, end_lat, end_lng),
                    None,
                )
    except (KeyError, TypeError, ValueError, RuntimeError):
        return base

    if not places:
        return base
    return {**base, "status": "ready", "places": places, "legs": legs}
