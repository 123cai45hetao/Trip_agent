"""路线排程：分天、单日排序与时间轴生成。

- 路线耗时：优先用腾讯真实路线矩阵（matrix）；没有矩阵时才退回直线估算
- 排序：点数 ≤8 枚举求总耗时（或总路程）最短；更多时用多起点最近邻
- 时间轴：每天从 start_time 起算；午餐 11:30–13:00、晚餐 19:00–20:30 占位（暂停后继续）
"""
from __future__ import annotations

import math
from itertools import permutations

# 各分类景点的默认停留时长（分钟），匹配不到用 DEFAULT_STAY_MIN
STAY_RULES = [
    ("游乐场", 180),
    ("国家级景点", 150),
    ("风景名胜", 120),
    ("植物园", 120),
    ("博物馆", 120),
    ("公园", 90),
]
DEFAULT_STAY_MIN = 120


def stay_minutes(category: str | None) -> int:
    """按景点分类给默认停留时长（分钟）。"""
    for word, minutes in STAY_RULES:
        if word in (category or ""):
            return minutes
    return DEFAULT_STAY_MIN


def distance_km(a: dict, b: dict) -> float:
    """两点直线距离（公里），经纬度平面近似。"""
    mid_lat = math.radians((a["lat"] + b["lat"]) / 2)
    dx = (b["lng"] - a["lng"]) * 111.0 * math.cos(mid_lat)
    dy = (b["lat"] - a["lat"]) * 111.0
    return math.hypot(dx, dy)


def leg_estimate(km: float) -> tuple[str, int]:
    """直线距离 -> (交通方式, 预计分钟数)。

    1.5 km 内按步行 12 分钟/公里；更远按路网系数 1.3、22 km/h 加 8 分钟候车估算。
    """
    if km <= 1.5:
        minutes = max(5, int(round(km * 12 / 5) * 5))
        return "步行（估算）", minutes
    minutes = int(round(((km * 1.3) / 22 * 60 + 8) / 5) * 5)
    return "地铁/公交（估算）", max(10, minutes)


def split_days(spots: list[dict], days: int) -> list[list[dict]]:
    """按经度从西到东排序后按天均分，位置相近的点落在同一天。"""
    if days <= 1 or not spots:
        return [list(spots)]
    ordered = sorted(spots, key=lambda s: (s["lng"], s["lat"]))
    base, extra = divmod(len(ordered), days)
    groups, start = [], 0
    for d in range(days):
        count = base + (1 if d < extra else 0)
        chunk = ordered[start:start + count]
        start += count
        if chunk:
            groups.append(chunk)
    return groups


MODE_LABELS = {
    "transit": "地铁/公交",
    "walk": "步行",
    "drive": "驾车",
    "bicycling": "骑行",
}


def _matrix_leg(matrix: dict | None, a: dict, b: dict) -> dict | None:
    if not matrix:
        return None
    return matrix.get((a["poi_id"], b["poi_id"]))


def _leg_mode_label(leg: dict) -> str:
    base = MODE_LABELS.get(leg.get("mode"), "地铁/公交")
    return base + ("（估算）" if leg.get("estimated") else "（腾讯路线）")


def leg_cost(a: dict, b: dict, matrix: dict | None) -> float:
    """排序用的单段代价：有矩阵用耗时分钟；否则用直线公里。"""
    leg = _matrix_leg(matrix, a, b)
    if leg is not None:
        return float(leg.get("duration_min") or 0)
    if matrix:
        _, minutes = leg_estimate(distance_km(a, b))
        return float(minutes)
    return distance_km(a, b)


def _route_metric(order, matrix: dict | None,
                  start_anchor: dict | None = None, end_anchor: dict | None = None) -> float:
    total = sum(leg_cost(order[i], order[i + 1], matrix) for i in range(len(order) - 1))
    if order and start_anchor is not None:
        total += leg_cost(start_anchor, order[0], matrix)
    if order and end_anchor is not None:
        total += leg_cost(order[-1], end_anchor, matrix)
    return total


def order_spots(spots: list[dict], matrix: dict | None = None,
                start_anchor: dict | None = None, end_anchor: dict | None = None) -> tuple[list[dict], float]:
    """排定一天内景点的先后顺序。

    传了矩阵时按总耗时（分钟）最小化，返回 (顺序, 总耗时分钟)；
    未传矩阵时按总直线距离最小化，返回 (顺序, 总直线公里)。
    传了 start_anchor / end_anchor 时，把“起点→第一个点 / 最后一个点→终点”的路程也算进去。
    """
    n = len(spots)
    if n <= 1:
        return list(spots), 0.0

    if n <= 8:
        best_order, best_cost, best_key = None, None, None
        for perm in permutations(spots):
            cost = _route_metric(perm, matrix, start_anchor, end_anchor)
            # 代价相同时：起点选择序号靠前的优先，再按 poi_id 保证结果稳定
            key = (round(cost, 6), perm[0].get("selection_rank", 999),
                   tuple(s["poi_id"] for s in perm))
            if best_key is None or key < best_key:
                best_order, best_cost, best_key = list(perm), cost, key
        return best_order, best_cost

    best_order, best_cost = None, None
    for start in spots:
        remaining = [s for s in spots if s is not start]
        route = [start]
        while remaining:
            cur = route[-1]
            nxt = min(remaining, key=lambda s: (leg_cost(cur, s, matrix), s["poi_id"]))
            route.append(nxt)
            remaining.remove(nxt)
        cost = _route_metric(route, matrix, start_anchor, end_anchor)
        if best_cost is None or cost < best_cost - 1e-9:
            best_order, best_cost = route, cost
    return best_order, best_cost


def add_minutes(hhmm: str, minutes: int) -> str:
    """时刻加分钟数，返回 HH:MM（按 24 小时取模）。"""
    h, m = map(int, hhmm.split(":"))
    total = h * 60 + m + int(minutes)
    h2, m2 = divmod(total, 60)
    return f"{h2 % 24:02d}:{m2:02d}"


def _anchor_brief(anchor: dict | None) -> dict | None:
    if not anchor:
        return None
    return {
        "poi_id": anchor.get("poi_id"),
        "name": anchor.get("name"),
        "address": anchor.get("address"),
    }


def choose_lodging(lodgings: list[dict] | None, spots: list[dict]) -> dict | None:
    """从已核实住宿里选一家离景点群较近的当多天行程的住宿锚点。"""
    verified = [
        x for x in (lodgings or [])
        if x.get("verified") and x.get("lat") is not None and x.get("lng") is not None
    ]
    if not verified or not spots:
        return None
    clat = sum(float(s["lat"]) for s in spots) / len(spots)
    clng = sum(float(s["lng"]) for s in spots) / len(spots)
    best = min(
        verified,
        key=lambda x: distance_km({"lat": clat, "lng": clng}, {"lat": x["lat"], "lng": x["lng"]}),
    )
    anchor = dict(best)
    if not anchor.get("poi_id"):
        anchor["poi_id"] = "lodging_anchor"
    return anchor


MEAL_BLOCKS = (
    ("lunch", "午餐", "11:30", "13:00"),
    ("dinner", "晚餐", "19:00", "20:30"),
)
EVENING_START = "19:00"


def _to_min(hhmm: str) -> int:
    h, m = map(int, hhmm.split(":"))
    return h * 60 + m


def _fmt(minutes: int) -> str:
    total = minutes % (24 * 60)
    return f"{total // 60:02d}:{total % 60:02d}"


def _meal_item(kind: str, name: str, start: str, end: str) -> dict:
    return {"kind": kind, "name": name, "arrive": start, "leave": end,
            "stay_min": _to_min(end) - _to_min(start)}


def _consume(clock: int, minutes: int, done: set[str],
             blocks: tuple[tuple[str, str, str, str], ...] = MEAL_BLOCKS
             ) -> tuple[int, list[dict], set[str]]:
    """推进一段占用（路程或停留）：遇未用过的饭点就暂停并插入餐占位，饭后续剩余。"""
    done = set(done)
    meals: list[dict] = []
    remaining = int(minutes or 0)
    while remaining > 0:
        inside = next((b for b in blocks
                       if b[0] not in done and _to_min(b[2]) <= clock < _to_min(b[3])), None)
        if inside:
            kind, name, start, end = inside
            clock = _to_min(end)
            done.add(kind)
            meals.append(_meal_item(kind, name, start, end))
            continue
        upcoming = None
        for b in blocks:
            if b[0] in done:
                continue
            bs = _to_min(b[2])
            if clock < bs < clock + remaining and (upcoming is None or bs < _to_min(upcoming[2])):
                upcoming = b
        if upcoming is None:
            clock += remaining
            remaining = 0
            break
        kind, name, start, end = upcoming
        remaining -= _to_min(start) - clock
        done.add(kind)
        meals.append(_meal_item(kind, name, start, end))
        clock = _to_min(end)
    return clock, meals, done


def _stay_pieces(arrive_clock: int, leave_clock: int, meals: list[dict]) -> list[tuple]:
    """把被餐占位打断的景点停留按时序切成 [景点片段 | 餐占位] 列表（片段为 (start, end) 分钟）。"""
    pieces: list[tuple] = []
    cur = arrive_clock
    for m in meals:
        ms, me = _to_min(m["arrive"]), _to_min(m["leave"])
        if ms > cur:
            pieces.append(("spot", cur, ms))
        pieces.append(("meal", m))
        cur = max(cur, me)
    if leave_clock > cur:
        pieces.append(("spot", cur, leave_clock))
    return pieces


def build_day(spots: list[dict], start_time: str = "09:30", matrix: dict | None = None,
              start_anchor: dict | None = None, end_anchor: dict | None = None,
              no_evening: bool = False, fixed_order: bool = False) -> dict:
    """把一天的景点排成时间轴。

    fixed_order=True（P6 清单编辑）：完全按传入顺序连线排时间，不做景点顺序优化；
    默认 False 时仍走 order_spots 找最短路线。

    - 传 start_anchor / end_anchor（多天行程的酒店/民宿）时：从住宿出发 / 最后回住宿，两端可只传一端；
    - 都不传（单天行程）时：从第一个景点开始、到最后一个景点结束；
    - 有矩阵时用腾讯真实路线耗时，没有矩阵时才退回直线估算；
    - 午餐 11:30–13:00、晚餐 19:00–20:30 占位：活动跨饭点时暂停、饭后续剩余；
      被餐点打断的景点在时间轴上拆成两段（segment=start / continue），餐占位夹在两段之间；
    - no_evening=True（带娃 / 带爸妈）：只有午餐占位，景点须在 19:00 前结束，排不进的记进 unplaced；
      没有住宿锚点时，当天结束后固定追加 19:00–20:30 晚餐占位（结束时间记 20:30）；
      有住宿锚点时「回住宿」是最后一项，不再补晚餐占位。
    """
    if fixed_order:
        order = list(spots)
    else:
        order, _ = order_spots(spots, matrix, start_anchor, end_anchor)
    blocks = tuple(b for b in MEAL_BLOCKS if not (no_evening and b[0] == "dinner"))
    items, total_travel, total_km = [], 0, 0
    unplaced: list[str] = []
    prev = None
    clock = _to_min(start_time)
    done: set[str] = set()

    for idx, s in enumerate(order):
        travel_km = travel_min = None
        travel_mode = None
        if prev is None:
            if start_anchor is not None:
                leg = _matrix_leg(matrix, start_anchor, s)
                if leg is not None:
                    travel_min = int(leg.get("duration_min") or 0)
                    travel_km = float(leg.get("distance_km") or 0.0)
                    travel_mode = _leg_mode_label(leg)
                else:
                    km = distance_km(start_anchor, s)
                    travel_mode, travel_min = leg_estimate(km)
                    travel_km = km
        else:
            leg = _matrix_leg(matrix, prev, s)
            if leg is not None:
                travel_min = int(leg.get("duration_min") or 0)
                travel_km = float(leg.get("distance_km") or 0.0)
                travel_mode = _leg_mode_label(leg)
            else:
                km = distance_km(prev, s)
                travel_mode, travel_min = leg_estimate(km)
                travel_km = km

        arrive_clock, travel_meals, done_travel = _consume(clock, travel_min or 0, done, blocks)
        stay = stay_minutes(s.get("category"))
        leave_clock, stay_meals, done_stay = _consume(arrive_clock, stay, done_travel, blocks)

        if no_evening and leave_clock > _to_min(EVENING_START):
            unplaced = [o.get("name") or "" for o in order[idx:]]
            break

        if travel_min is not None:
            total_travel += travel_min
            total_km += travel_km
        items.extend(travel_meals)
        if stay_meals:
            first = True
            for piece in _stay_pieces(arrive_clock, leave_clock, stay_meals):
                if piece[0] == "meal":
                    items.append(piece[1])
                    continue
                _, seg_start, seg_end = piece
                items.append({
                    "kind": "spot",
                    "segment": "start" if first else "continue",
                    "poi_id": s["poi_id"],
                    "name": s["name"],
                    "arrive": _fmt(seg_start),
                    "leave": _fmt(seg_end),
                    "stay_min": seg_end - seg_start,
                    "travel_mode": travel_mode if first else None,
                    "travel_min": travel_min if first else None,
                    "travel_km": round(travel_km, 1) if (first and travel_km is not None) else None,
                    "reason": s.get("reason", "") if first else "",
                    "evidence_ids": list(s.get("evidence_ids") or []) if first else [],
                })
                first = False
        else:
            items.append({
                "kind": "spot",
                "poi_id": s["poi_id"],
                "name": s["name"],
                "arrive": _fmt(arrive_clock),
                "leave": _fmt(leave_clock),
                "stay_min": stay,
                "travel_mode": travel_mode,
                "travel_min": travel_min,
                "travel_km": round(travel_km, 1) if travel_km is not None else None,
                "reason": s.get("reason", ""),
                "evidence_ids": list(s.get("evidence_ids") or []),
            })
        prev = s
        clock = leave_clock
        done = done_stay

    return_leg = None
    end_clock = clock
    if end_anchor is not None and prev is not None:
        last = prev
        leg = _matrix_leg(matrix, last, end_anchor)
        if leg is not None:
            r_min = int(leg.get("duration_min") or 0)
            r_km = float(leg.get("distance_km") or 0.0)
            r_mode = _leg_mode_label(leg)
        else:
            km = distance_km(last, end_anchor)
            r_mode, r_min = leg_estimate(km)
            r_km = km
        r_clock, r_meals, _ = _consume(clock, r_min, done, blocks)
        total_travel += r_min
        total_km += r_km
        items.extend(r_meals)
        end_clock = r_clock
        return_leg = {
            "mode": r_mode, "travel_min": r_min,
            "travel_km": round(r_km, 1),
            "arrive": _fmt(end_clock),
        }

    # 带娃/带爸妈的 19:00 晚餐占位只在“当天没有住宿锚点”时补在最后；
    # 有住宿锚点时「回住宿」永远是最后一项（不能让 19:00 的晚餐时间跑到住宿后面）
    if no_evening and prev is not None and end_anchor is None:
        items.append(_meal_item("dinner", "晚餐", "19:00", "20:30"))
        end_clock = max(end_clock, _to_min("20:30"))

    return {
        "start_time": start_time,
        "end_time": _fmt(end_clock),
        "total_travel_min": total_travel,
        "total_km": round(total_km, 1),
        "items": items,
        "start_anchor": _anchor_brief(start_anchor),
        "end_anchor": _anchor_brief(end_anchor),
        "return_leg": return_leg,
        "unplaced": unplaced,
    }
