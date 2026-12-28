"""P6 清单式编辑：不调 LLM 的确定性编辑操作。

支持 op：lock / unlock / remove / add / move / optimize_day / set_cost / set_hotel。

原则：
- 编辑只改被改的那一天：默认按用户排定的顺序连线（build_day fixed_order=True），
  不自动重新排序；`optimize_day` 才用原来的 order_spots 重排当天。
- 时间从宽：编辑不跑 23:00 / 路上 180 分钟诊断，也不套「带娃/带爸妈 19:00 前结束」的
  开放时间截断——默认按用户摆的顺序自由连线（餐食只作途中占位，不会把人截断到 unplaced）。
- 锁定：锁定某天 = 不能删、不能移走；后续「换一批/太赶」由 select/solve 侧另行保留。
- 预算手填：门票按景点存（删点自动去掉），住宿存一次付清总价，备注「您已填写的」。
- 自己的酒店：腾讯地点搜索核实 → 作住宿锚点重算首尾，默认一家住全程。
- 每次编辑重算当天时间轴、totals、budget、citations 与 itinerary.map。
"""
from __future__ import annotations

import json
import math
import sqlite3
import time
from copy import deepcopy
from pathlib import Path

from app.agent import research
from app.providers import tencent_map
from app.services.budget import build_budget
from app.solver.map_data import build_itinerary_map
from app.solver.matrix import build_travel_matrix
from app.solver.route import build_day

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_GEOMETRY_CACHE_PATH = ROOT / "data" / "map_geometry_cache.sqlite"
GEOMETRY_TTL_SEC = 7 * 86400
MAX_AMOUNT = 1_000_000
OPS = frozenset({"lock", "unlock", "remove", "add", "move", "optimize_day",
                 "set_cost", "set_hotel"})


class EditError(ValueError):
    """编辑操作不合法；code 用于（后续）错误码，message 直接展示给用户。"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _fail(code: str, message: str) -> None:
    raise EditError(code, message)


# ---------------- 地图折线短期缓存（默认 fetcher） ----------------

def _geometry_fetcher_cached(mode: str, from_point: dict, to_point: dict) -> dict:
    """腾讯路线折线 + 7 天 SQLite 缓存：编辑后未变的段不再重复调接口。"""
    key = (f"{mode}|{float(from_point['lat']):.5f},{float(from_point['lng']):.5f}"
           f"|{float(to_point['lat']):.5f},{float(to_point['lng']):.5f}")
    path = DEFAULT_GEOMETRY_CACHE_PATH
    conn = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path), timeout=5.0)
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS geometry_cache ("
            "cache_key TEXT PRIMARY KEY, payload TEXT NOT NULL, expires_at REAL NOT NULL)"
        )
        row = conn.execute(
            "SELECT payload, expires_at FROM geometry_cache WHERE cache_key = ?", (key,)
        ).fetchone()
        if row and float(row[1]) > time.time():
            try:
                return json.loads(row[0])
            except Exception:
                pass
    except Exception:
        pass

    data = tencent_map.fetch_route_geometry(mode, from_point, to_point)
    try:
        if conn is not None:
            conn.execute(
                "INSERT OR REPLACE INTO geometry_cache (cache_key, payload, expires_at) VALUES (?, ?, ?)",
                (key, json.dumps(data, ensure_ascii=False), time.time() + GEOMETRY_TTL_SEC),
            )
            conn.commit()
    except Exception:
        pass
    finally:
        if conn is not None:
            conn.close()
    return data


# ---------------- 状态读取与校验 ----------------

def _cands_by_id(state: dict) -> dict:
    return {
        c["poi_id"]: c for c in (state.get("candidates") or [])
        if isinstance(c, dict) and c.get("poi_id") and c.get("verified")
    }


def _lodgings_by_id(state: dict) -> dict:
    return {
        x["poi_id"]: x for x in (state.get("lodgings") or [])
        if isinstance(x, dict) and x.get("poi_id")
    }


def _is_spot_head(item: dict) -> bool:
    return item.get("kind", "spot") == "spot" and item.get("segment") != "continue"


def _day_spot_ids(day: dict) -> list[str]:
    return [it.get("poi_id") for it in (day.get("items") or []) if isinstance(it, dict) and _is_spot_head(it)]


def _locate(days: list[dict]) -> dict[str, tuple[int, dict]]:
    """poi_id -> (day_index, 主段 item)；同一点只认第一次出现。"""
    out: dict[str, tuple[int, dict]] = {}
    for idx, day in enumerate(days):
        for it in day.get("items") or []:
            if isinstance(it, dict) and _is_spot_head(it) and it.get("poi_id"):
                out.setdefault(str(it["poi_id"]), (idx, it))
    return out


def _day_spots(day: dict, cands: dict) -> list[dict]:
    """把一天的景点按当前时间轴顺序还原成排程输入（带候选坐标/属性）。"""
    out: list[dict] = []
    for it in day.get("items") or []:
        if not isinstance(it, dict) or not _is_spot_head(it):
            continue
        pid = str(it.get("poi_id") or "")
        cand = cands.get(pid) or {}
        if cand.get("lat") is None or cand.get("lng") is None:
            _fail("edit_not_found", "这个地点缺少坐标信息，暂时没法调整。")
        out.append({
            "poi_id": pid,
            "name": it.get("name") or cand.get("name") or "",
            "lng": cand.get("lng"),
            "lat": cand.get("lat"),
            "category": cand.get("category"),
            "reason": it.get("reason") or "",
            "evidence_ids": list(it.get("evidence_ids") or []),
            "selection_rank": len(out),
        })
    return out


def _full_anchor(brief: dict | None, lodging_by_id: dict) -> dict | None:
    """日程里的锚点只是摘要（poi_id/name/address），排程需要带坐标的完整住宿记录。"""
    if not isinstance(brief, dict):
        return None
    full = lodging_by_id.get(brief.get("poi_id"))
    if isinstance(full, dict) and full.get("lat") is not None and full.get("lng") is not None:
        return full
    return None


def _anchor_brief(anchor: dict | None) -> dict | None:
    if not anchor:
        return None
    return {
        "poi_id": anchor.get("poi_id"),
        "name": anchor.get("name"),
        "address": anchor.get("address"),
    }


def _parse_day(raw, n_days: int) -> int:
    """天号（1 起）→ 内部 0 起下标。"""
    try:
        day_no = int(raw)
    except (TypeError, ValueError):
        _fail("edit_bad_op", "没有指定要调整哪一天。")
    if day_no < 1 or day_no > n_days:
        _fail("edit_bad_op", f"没有第 {day_no} 天，无法调整。")
    return day_no - 1


def _parse_position(raw, size: int) -> int:
    """插入位置（0..size）；不传默认放末尾。"""
    if raw is None:
        return size
    try:
        pos = int(raw)
    except (TypeError, ValueError):
        _fail("edit_bad_op", "插入位置不合法。")
    return max(0, min(size, pos))


def _reason_for(cand: dict) -> str:
    acts = [str(a).strip() for a in (cand.get("activities") or []) if str(a).strip()]
    text = "、".join(acts[:2]) if acts else str(cand.get("summary") or "").strip()
    return (text or "顺路可逛，适合安排进当天行程")[:40]


def _unplaced_note(day: dict) -> str:
    names = [n for n in (day.get("unplaced") or []) if n]
    if not names:
        return ""
    return "；" + "、".join(names) + " 没排进 19:00 前"


# ---------------- 手填预算与自定义酒店 ----------------

def _parse_amount(raw) -> int | None:
    """手填金额：空/None = 清除；其余须是 0..MAX_AMOUNT 的数字。"""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    if isinstance(raw, bool):
        _fail("edit_bad_op", "金额要填 0 以上的数字。")
    try:
        number = float(raw)
    except (TypeError, ValueError):
        _fail("edit_bad_op", "金额要填 0 以上的数字。")
    if not math.isfinite(number) or number < 0 or number > MAX_AMOUNT:
        _fail("edit_bad_op", f"金额要填 0 到 {MAX_AMOUNT} 之间的数字。")
    return int(round(number))


def _manual_of(state: dict) -> dict:
    """规整手填预算：{tickets: {poi_id: 元}, lodging: 元}；不合法项直接丢掉。"""
    mc = state.get("manual_costs") if isinstance(state.get("manual_costs"), dict) else {}
    tickets: dict[str, int] = {}
    raw_tickets = mc.get("tickets") if isinstance(mc.get("tickets"), dict) else {}
    for pid, value in raw_tickets.items():
        amount = _parse_amount_safe(value)
        if pid and amount is not None:
            tickets[str(pid)] = amount
    out: dict = {"tickets": tickets}
    lodging = _parse_amount_safe(mc.get("lodging"))
    if lodging is not None:
        out["lodging"] = lodging
    return out


def _parse_amount_safe(value) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or number < 0 or number > MAX_AMOUNT:
        return None
    return int(round(number))


def _budget_of(days: list[dict], constraints: dict, manual_costs: dict) -> dict:
    return build_budget({"days": days}, constraints or {}, manual_costs)


def _search_hotel(city: str, name: str) -> list[dict]:
    """默认酒店核实：复用腾讯地点搜索的 7 天缓存。"""
    return research._search_poi_cached(city, name, limit=5)


def _hotel_error_message(exc: Exception) -> str:
    kind = getattr(exc, "kind", "")
    msg = str(exc)
    low = msg.lower()
    if kind == "quota" or "status=121" in msg or "额度" in msg or "quota" in low:
        return "腾讯地图地点核实今天的额度用完了，暂时没法核实这家住宿，等额度恢复（明天）再试一次吧。"
    if kind == "rate_limit" or "status=120" in msg or "频繁" in msg or "rate limit" in low:
        return "腾讯地图核实请求有点频繁，稍等几秒再试一次吧。"
    return "腾讯地图暂时用不了，没法核实这家住宿，稍后再试一次吧。"


def _verify_hotel(city: str, name: str, poi_searcher=None) -> dict:
    """腾讯地点搜索核实酒店名，返回最匹配的条目；查不到/报错抛 EditError。"""
    searcher = poi_searcher or _search_hotel
    try:
        hits = searcher(city, name)
    except EditError:
        raise
    except Exception as exc:
        _fail("edit_hotel_unavailable", _hotel_error_message(exc))
    key = research._norm(name)
    scored = [(research._lodging_score(h, key), h) for h in (hits or []) if isinstance(h, dict)]
    scored = [(sc, h) for sc, h in scored if sc > 0 and h.get("lat") is not None and h.get("lng") is not None]
    if not scored:
        _fail("edit_hotel_not_found", f"没在腾讯地图上核实到「{name}」，换个更完整的酒店名再试试。")
    return max(scored, key=lambda x: x[0])[1]


def _anchor_layout(n_days: int, hotel: dict) -> list[tuple[dict | None, dict | None]]:
    """多天默认一家酒店住全程：首日送去、中间往返、最后从酒店出发。"""
    if n_days <= 1:
        return [(None, None)] * n_days
    out: list[tuple[dict | None, dict | None]] = []
    for i in range(n_days):
        if i == 0:
            out.append((None, hotel))
        elif i == n_days - 1:
            out.append((hotel, None))
        else:
            out.append((hotel, hotel))
    return out


# ---------------- 重排与联动重算 ----------------

def _rebuild_day(itinerary: dict, state: dict, day_index: int, spots: list[dict],
                 *, optimize: bool, matrix_builder=None) -> None:
    """重排指定一天并替换回 itinerary（原地修改）。"""
    day = itinerary["days"][day_index]
    lodging_by_id = _lodgings_by_id(state)
    start_anchor = _full_anchor(day.get("start_anchor"), lodging_by_id)
    end_anchor = _full_anchor(day.get("end_anchor"), lodging_by_id)
    points = list(spots) + [a for a in (start_anchor, end_anchor) if a]
    matrix: dict = {}
    if len(points) > 1:
        builder = matrix_builder or build_travel_matrix
        try:
            matrix = builder(points, mode="transit")
        except Exception:
            matrix = {}
    # 解除开放时间限制：编辑时取消带娃/带爸妈 19:00 截断，用户怎么摆就怎么排
    plan = build_day(
        spots, start_time="09:30", matrix=matrix,
        start_anchor=start_anchor, end_anchor=end_anchor,
        no_evening=False, fixed_order=not optimize,
    )
    itinerary["days"][day_index] = {"day": day.get("day"), "date": day.get("date"), **plan}


def _refresh(state: dict, itinerary: dict, selected: dict, *, matrix_builder=None,
             geometry_fetcher=None) -> tuple[dict, list[dict]]:
    """重算 totals、budget、citations 与 itinerary.map；返回 (budget, citations)。"""
    cands = _cands_by_id(state)
    lodging_by_id = _lodgings_by_id(state)
    days = itinerary.get("days") or []

    spot_count = sum(1 for d in days for it in (d.get("items") or [])
                     if isinstance(it, dict) and _is_spot_head(it))
    itinerary["totals"] = {
        "spot_count": spot_count,
        "total_km": round(sum(float(d.get("total_km") or 0) for d in days), 1),
        "total_travel_min": int(sum(int(d.get("total_travel_min") or 0) for d in days)),
    }

    # 地图：先按最终日程重取各天点对（走路线缓存），再补折线（走折线缓存/注入的 fetcher）
    builder = matrix_builder or build_travel_matrix
    points_by_id: dict[str, dict] = {}
    all_matrix: dict = {}
    for day in days:
        spots = _day_spots(day, cands)
        start_anchor = _full_anchor(day.get("start_anchor"), lodging_by_id)
        end_anchor = _full_anchor(day.get("end_anchor"), lodging_by_id)
        pts = list(spots) + [a for a in (start_anchor, end_anchor) if a]
        for p in pts:
            if p.get("poi_id") and p.get("lat") is not None and p.get("lng") is not None:
                points_by_id[str(p["poi_id"])] = p
        if len(pts) > 1:
            try:
                all_matrix.update(builder(pts, mode="transit"))
            except Exception:
                pass
    itinerary["map"] = build_itinerary_map(
        itinerary,
        points_by_id=points_by_id,
        matrix=all_matrix,
        fetcher=geometry_fetcher or _geometry_fetcher_cached,
    )

    c = state.get("constraints") or {}
    budget = build_budget({"days": days}, c, state.get("manual_costs"))

    by_ev = {e["ev_id"]: e for e in (state.get("evidence") or []) if isinstance(e, dict) and e.get("ev_id")}
    used: list[str] = []
    for p in selected.get("picks") or []:
        for ev in p.get("evidence_ids") or []:
            if ev not in used:
                used.append(ev)
    citations = [
        {k: by_ev[ev].get(k) for k in
         ("ev_id", "title", "url", "source_type", "publish_date", "fetched_at", "is_stale")}
        for ev in used if ev in by_ev
    ]
    return budget, citations


# ---------------- 对外入口 ----------------

def apply_edit(state: dict, payload: dict, *, matrix_builder=None,
               geometry_fetcher=None, poi_searcher=None) -> dict:
    """执行一次编辑，返回要写回 state 的字段（不修改入参）。

    抛 EditError 表示操作不合法（code/message 可直接给前端展示）。
    poi_searcher(city, name) -> list[dict] 仅测试注入用；默认走腾讯地点搜索（带缓存）。
    """
    payload = payload or {}
    op = str(payload.get("op") or "").strip()
    if op not in OPS:
        _fail("edit_bad_op", "不支持的调整操作。")
    itinerary_src = state.get("itinerary")
    if not isinstance(itinerary_src, dict) or not itinerary_src.get("days"):
        _fail("edit_no_trip", "还没有可调整的行程，先生成一版吧。")

    itinerary = deepcopy(itinerary_src)
    days = itinerary["days"]
    cands = _cands_by_id(state)
    current = _locate(days)
    locks = [dict(x) for x in (state.get("locks") or []) if isinstance(x, dict) and x.get("poi_id")]
    selected = deepcopy(state.get("selected") or {"picks": []})
    if not isinstance(selected.get("picks"), list):
        selected["picks"] = []
    picks = selected["picks"]
    excluded = list(state.get("excluded_pois") or [])
    n_days = len(days)
    mc = _manual_of(state)
    reply = ""

    if op == "lock":
        pid = str(payload.get("poi_id") or "")
        hit = current.get(pid)
        if not hit:
            _fail("edit_not_found", "行程里找不到这个地点，刷新一下再试。")
        day_idx, item = hit
        if payload.get("day") is not None and _parse_day(payload["day"], n_days) != day_idx:
            _fail("edit_bad_op", "只能锁定地点当前所在的那一天。")
        locks = [x for x in locks if x.get("poi_id") != pid]
        locks.append({"poi_id": pid, "name": item.get("name") or "", "day": day_idx + 1})
        reply = f"已把「{item.get('name')}」锁定在第 {day_idx + 1} 天。"
        return {"itinerary": itinerary, "locks": locks, "selected": selected,
                "excluded_pois": excluded, "manual_costs": mc, "reply": reply}

    if op == "unlock":
        pid = str(payload.get("poi_id") or "")
        hit = current.get(pid)
        name = hit[1].get("name") if hit else ""
        locks = [x for x in locks if x.get("poi_id") != pid]
        reply = f"已解锁「{name}」。" if name else "已解锁。"
        return {"itinerary": itinerary, "locks": locks, "selected": selected,
                "excluded_pois": excluded, "manual_costs": mc, "reply": reply}

    if op == "set_cost":
        kind = str(payload.get("kind") or "").strip()
        if kind not in ("ticket", "lodging"):
            _fail("edit_bad_op", "不支持的预算项目。")
        amount = _parse_amount(payload.get("amount"))
        if kind == "ticket":
            pid = str(payload.get("poi_id") or "")
            hit = current.get(pid)
            if not hit:
                _fail("edit_not_found", "行程里找不到这个地点，刷新一下再试。")
            name = hit[1].get("name") or ""
            if amount is None:
                mc["tickets"].pop(pid, None)
                reply = f"已清空「{name}」的门票。"
            else:
                mc["tickets"][pid] = amount
                reply = f"已记录「{name}」门票 {amount} 元。"
        else:
            if amount is None:
                mc.pop("lodging", None)
                reply = "已清空住宿总价。"
            else:
                mc["lodging"] = amount
                reply = f"已记录住宿总价 {amount} 元。"
        budget = _budget_of(days, state.get("constraints") or {}, mc)
        return {"itinerary": itinerary, "locks": locks, "selected": selected,
                "excluded_pois": excluded, "manual_costs": mc, "budget": budget, "reply": reply}

    if op == "set_hotel":
        name = str(payload.get("name") or "").strip()
        if not name:
            _fail("edit_bad_op", "酒店名称不能为空。")
        if len(name) > 60:
            _fail("edit_bad_op", "酒店名称太长了，写简短一点。")
        city = str(((state.get("constraints") or {}).get("city")) or "").strip()
        if not city:
            _fail("edit_bad_op", "还缺城市信息，没法核实这家住宿。")
        match = _verify_hotel(city, name, poi_searcher)
        hotel_name = str(match.get("name") or name).strip()
        amount = _parse_amount(payload.get("amount"))
        if amount is not None:
            mc["lodging"] = amount
        hotel = {
            "poi_id": str(match.get("poi_id") or "hotel_user"),
            "name": hotel_name,
            "address": match.get("address") or "",
            "category": match.get("category") or "住宿服务",
            "district": match.get("district") or "",
            "area": match.get("district") or "",
            "lat": float(match["lat"]),
            "lng": float(match["lng"]),
            "verified": True,
            "price_range": (f"您已填写 ¥{amount}" if amount is not None else "未核实"),
            "evidence_ids": [],
            "source": "user",
        }
        lodgings = [x for x in (state.get("lodgings") or [])
                    if isinstance(x, dict) and x.get("poi_id") != hotel["poi_id"]]
        lodgings.append(hotel)
        itinerary["lodging"] = {"poi_id": hotel["poi_id"], "name": hotel["name"],
                                "address": hotel["address"]}
        state2 = {**state, "lodgings": lodgings, "manual_costs": mc}
        for idx, (s_anchor, e_anchor) in enumerate(_anchor_layout(n_days, hotel)):
            day = days[idx]
            day["start_anchor"], day["end_anchor"] = _anchor_brief(s_anchor), _anchor_brief(e_anchor)
            spots = _day_spots(day, cands)
            _rebuild_day(itinerary, state2, idx, spots, optimize=False,
                         matrix_builder=matrix_builder)
        budget, citations = _refresh(state2, itinerary, selected, matrix_builder=matrix_builder,
                                     geometry_fetcher=geometry_fetcher)
        reply = f"已把「{hotel_name}」设为住宿，首尾路线已重新计算。"
        return {"itinerary": itinerary, "locks": locks, "selected": selected,
                "excluded_pois": excluded, "manual_costs": mc, "lodgings": lodgings,
                "budget": budget, "citations": citations, "reply": reply}

    if op == "remove":
        pid = str(payload.get("poi_id") or "")
        hit = current.get(pid)
        if not hit:
            _fail("edit_not_found", "行程里找不到这个地点，刷新一下再试。")
        if any(x.get("poi_id") == pid for x in locks):
            _fail("edit_locked", "这个地点已锁定，先解锁再删除。")
        day_idx, item = hit
        day = days[day_idx]
        spots = [s for s in _day_spots(day, cands) if s["poi_id"] != pid]
        _rebuild_day(itinerary, state, day_idx, spots, optimize=False, matrix_builder=matrix_builder)
        selected["picks"] = [p for p in picks if p.get("poi_id") != pid]
        if pid not in excluded:
            excluded.append(pid)
        mc["tickets"].pop(pid, None)          # 删点自动去掉手填门票
        state2 = {**state, "manual_costs": mc}
        budget, citations = _refresh(state2, itinerary, selected, matrix_builder=matrix_builder,
                                     geometry_fetcher=geometry_fetcher)
        reply = f"已删除「{item.get('name')}」，第 {day_idx + 1} 天已重新排时间{_unplaced_note(days[day_idx])}。"
        return {"itinerary": itinerary, "locks": locks, "selected": selected,
                "excluded_pois": excluded, "manual_costs": mc, "budget": budget,
                "citations": citations, "reply": reply}

    if op == "add":
        pid = str(payload.get("poi_id") or "")
        cand = cands.get(pid)
        if not cand or pid in excluded or cand.get("lat") is None or cand.get("lng") is None:
            _fail("edit_not_in_pool", "这个地点不在可添加的候选里。")
        if pid in current:
            _fail("edit_already_in", "这个地点已经在行程里了。")
        day_idx = _parse_day(payload.get("day"), n_days)
        day = days[day_idx]
        spots = _day_spots(day, cands)
        pos = _parse_position(payload.get("position"), len(spots))
        reason = _reason_for(cand)
        evidence_ids = list(cand.get("evidence_ids") or [])[:2]
        spots.insert(pos, {
            "poi_id": pid, "name": cand.get("name") or "", "lng": cand["lng"], "lat": cand["lat"],
            "category": cand.get("category"), "reason": reason,
            "evidence_ids": evidence_ids, "selection_rank": pos,
        })
        _rebuild_day(itinerary, state, day_idx, spots, optimize=False, matrix_builder=matrix_builder)
        picks.append({"poi_id": pid, "reason": reason, "evidence_ids": evidence_ids})
        budget, citations = _refresh(state, itinerary, selected, matrix_builder=matrix_builder,
                                     geometry_fetcher=geometry_fetcher)
        reply = f"已把「{cand.get('name')}」加到第 {day_idx + 1} 天{_unplaced_note(days[day_idx])}。"
        return {"itinerary": itinerary, "locks": locks, "selected": selected,
                "excluded_pois": excluded, "manual_costs": mc, "budget": budget,
                "citations": citations, "reply": reply}

    if op == "move":
        pid = str(payload.get("poi_id") or "")
        hit = current.get(pid)
        if not hit:
            _fail("edit_not_found", "行程里找不到这个地点，刷新一下再试。")
        if any(x.get("poi_id") == pid for x in locks):
            _fail("edit_locked", "这个地点已锁定，先解锁再移动。")
        src_idx, item = hit
        dst_idx = _parse_day(payload.get("day") if payload.get("day") is not None else src_idx + 1, n_days)
        src_spots = _day_spots(days[src_idx], cands)
        moving = next(s for s in src_spots if s["poi_id"] == pid)
        rest = [s for s in src_spots if s["poi_id"] != pid]
        name = item.get("name") or moving.get("name") or ""
        if dst_idx == src_idx:
            pos = _parse_position(payload.get("position"), len(rest))
            rest.insert(pos, moving)
            _rebuild_day(itinerary, state, src_idx, rest, optimize=False, matrix_builder=matrix_builder)
            reply = f"已调整「{name}」在第 {src_idx + 1} 天的位置{_unplaced_note(days[src_idx])}。"
        else:
            dst_spots = _day_spots(days[dst_idx], cands)
            pos = _parse_position(payload.get("position"), len(dst_spots))
            dst_spots.insert(pos, moving)
            _rebuild_day(itinerary, state, src_idx, rest, optimize=False, matrix_builder=matrix_builder)
            _rebuild_day(itinerary, state, dst_idx, dst_spots, optimize=False, matrix_builder=matrix_builder)
            reply = (f"已把「{name}」从第 {src_idx + 1} 天移到第 {dst_idx + 1} 天"
                     f"{_unplaced_note(days[dst_idx])}。")
        budget, citations = _refresh(state, itinerary, selected, matrix_builder=matrix_builder,
                                     geometry_fetcher=geometry_fetcher)
        return {"itinerary": itinerary, "locks": locks, "selected": selected,
                "excluded_pois": excluded, "manual_costs": mc, "budget": budget,
                "citations": citations, "reply": reply}

    # op == "optimize_day"
    day_idx = _parse_day(payload.get("day"), n_days)
    spots = _day_spots(days[day_idx], cands)
    if len(spots) < 2:
        reply = f"第 {day_idx + 1} 天只有一个地点，不用优化路线。"
        return {"itinerary": itinerary, "locks": locks, "selected": selected,
                "excluded_pois": excluded, "manual_costs": mc, "reply": reply}
    _rebuild_day(itinerary, state, day_idx, spots, optimize=True, matrix_builder=matrix_builder)
    budget, citations = _refresh(state, itinerary, selected, matrix_builder=matrix_builder,
                                 geometry_fetcher=geometry_fetcher)
    reply = f"已优化第 {day_idx + 1} 天的路线顺序{_unplaced_note(days[day_idx])}。"
    return {"itinerary": itinerary, "locks": locks, "selected": selected,
            "excluded_pois": excluded, "manual_costs": mc, "budget": budget,
            "citations": citations, "reply": reply}


def edit_options(state: dict) -> dict:
    """可添加的候选（verified、未在行程、未被排除）与当前锁定列表。"""
    itinerary = state.get("itinerary") or {}
    in_trip = set()
    for day in itinerary.get("days") or []:
        in_trip.update(_day_spot_ids(day))
    excluded = set(state.get("excluded_pois") or [])
    options = []
    for pid, cand in _cands_by_id(state).items():
        if pid in in_trip or pid in excluded:
            continue
        options.append({
            "poi_id": pid,
            "name": cand.get("name") or "",
            "category": cand.get("category"),
            "tags": list(cand.get("tags") or []),
            "best_for": list(cand.get("best_for") or []),
            "desc": _reason_for(cand),
        })
    return {
        "locks": [dict(x) for x in (state.get("locks") or []) if isinstance(x, dict)],
        "candidates": options[:15],
        "manual_costs": _manual_of(state),
    }
