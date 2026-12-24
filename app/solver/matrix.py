"""点对点真实路线矩阵：腾讯路线规划 + SQLite 缓存 + 限流重试 + 失败降级估算。

降级与预算（#3 长行程超时修复）：
- 只对同一天内的点算矩阵（由 node_solve 按天分组传入），不再全景点两两组合；
- 直线距离 > TRANSIT_MAX_KM 不做公交查询，直接估算；步行兜底只用于 <= WALK_FALLBACK_MAX_KM；
- 单次请求超时在 tencent_map.fetch_route（默认 6s），重试 1 次；整个 solve 的路线 API 总耗时受 deadline 约束；
- 失败/估算结果也写缓存，估算命中短 TTL（ESTIMATE_TTL_HOURS），下次不重复等。
"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from app.providers.tencent_map import fetch_route
from app.solver.route import distance_km, leg_estimate

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CACHE_PATH = ROOT / "data" / "route_cache.sqlite"
MIN_INTERVAL_SEC = 0.3
CACHE_TTL_DAYS = 7
ESTIMATE_TTL_HOURS = 6
SOLVE_ROUTE_BUDGET_SEC = 45.0
TRANSIT_MAX_KM = 25.0
WALK_FALLBACK_MAX_KM = 3.0


def _connect(cache_path: Path) -> sqlite3.Connection:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(cache_path))
    conn.execute(
        "CREATE TABLE IF NOT EXISTS route_cache ("
        "cache_key TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at REAL NOT NULL)"
    )
    return conn


def _cache_get(cache_path: Path | None, key: str, ttl_days: int,
               estimate_ttl_hours: float = ESTIMATE_TTL_HOURS) -> dict | None:
    if not cache_path or ttl_days <= 0:
        return None
    try:
        with _connect(cache_path) as conn:
            row = conn.execute(
                "SELECT payload, updated_at FROM route_cache WHERE cache_key = ?", (key,)
            ).fetchone()
    except Exception:
        return None
    if not row:
        return None
    payload, updated_at = row
    age = time.time() - float(updated_at)
    if age > ttl_days * 86400:
        return None
    try:
        data = json.loads(payload)
    except Exception:
        return None
    if isinstance(data, dict) and data.get("estimated") and age > estimate_ttl_hours * 3600:
        return None
    return data if isinstance(data, dict) else None


def _cache_set(cache_path: Path | None, key: str, payload: dict) -> None:
    if not cache_path:
        return
    try:
        with _connect(cache_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO route_cache (cache_key, payload, updated_at) VALUES (?, ?, ?)",
                (key, json.dumps(payload, ensure_ascii=False), time.time()),
            )
    except Exception:
        pass


def _point_key(p: dict) -> str:
    return f"{float(p['lat']):.5f},{float(p['lng']):.5f}"


def _pair_key(mode: str, a: dict, b: dict) -> str:
    x, y = sorted((_point_key(a), _point_key(b)))
    return f"{mode}|{x}|{y}"


def build_travel_matrix(
    spots: list[dict],
    mode: str = "transit",
    *,
    cache_path: Path | None = DEFAULT_CACHE_PATH,
    ttl_days: int = CACHE_TTL_DAYS,
    min_interval: float = MIN_INTERVAL_SEC,
    fetcher=None,
    retries: int = 1,
    sleeper=time.sleep,
    clock=time.monotonic,
    estimate_ttl_hours: float = ESTIMATE_TTL_HOURS,
    deadline: float | None = None,
) -> dict[tuple[str, str], dict]:
    """为传入的点两两取真实路线耗时，返回 {(poi_id_a, poi_id_b): leg}。

    leg 字段：mode / duration_min / distance_km / source（tencent 或 estimate）/ estimated。
    取不到路线时降级为直线估算并标 estimated=True，不伪装成真实路线。
    deadline 传另一个同源 clock 的绝对时间戳；到点后剩余点直接估算。
    """
    if fetcher is None:
        fetcher = fetch_route
    matrix: dict[tuple[str, str], dict] = {}
    if len(spots) < 2:
        return matrix

    last_call: float | None = None

    def call_api(use_mode: str, a: dict, b: dict) -> dict | None:
        nonlocal last_call
        if deadline is not None and clock() >= deadline:
            return None
        if last_call is not None:
            wait = last_call + min_interval - clock()
            if wait > 0:
                sleeper(wait)
        last_call = clock()
        for attempt in range(retries + 1):
            if deadline is not None and clock() >= deadline:
                return None
            try:
                return fetcher(use_mode, a, b)
            except Exception:
                if attempt < retries:
                    sleeper(0.5 * (attempt + 1))
        return None

    def make_estimate(a: dict, b: dict, use_mode: str) -> dict:
        km = distance_km(a, b)
        _, minutes = leg_estimate(km)
        return {
            "mode": use_mode,
            "duration_min": minutes,
            "distance_km": round(km, 1),
            "source": "estimate",
            "estimated": True,
        }

    for i in range(len(spots)):
        for j in range(i + 1, len(spots)):
            a, b = spots[i], spots[j]
            key = _pair_key(mode, a, b)
            entry = _cache_get(cache_path, key, ttl_days, estimate_ttl_hours)
            if entry is None:
                km = distance_km(a, b)
                over_budget = deadline is not None and clock() >= deadline
                too_far = mode != "walk" and km > TRANSIT_MAX_KM
                if over_budget or too_far:
                    entry = make_estimate(a, b, mode)
                    _cache_set(cache_path, key, entry)
                else:
                    raw = call_api(mode, a, b)
                    if raw is not None:
                        entry = {
                            "mode": mode,
                            "duration_min": int(raw["duration_min"]),
                            "distance_km": round(float(raw["distance_km"]), 1),
                            "source": "tencent",
                            "estimated": False,
                        }
                    else:
                        # 公交算路失败只在短距离时再试步行；远距离不拿步行硬兜底
                        raw_walk = None
                        if mode != "walk" and km <= WALK_FALLBACK_MAX_KM:
                            raw_walk = call_api("walk", a, b)
                        if raw_walk is not None:
                            entry = {
                                "mode": "walk",
                                "duration_min": int(raw_walk["duration_min"]),
                                "distance_km": round(float(raw_walk["distance_km"]), 1),
                                "source": "tencent",
                                "estimated": False,
                            }
                        else:
                            entry = make_estimate(a, b, mode)
                    # 估算/步行兜底也落缓存：估算短 TTL，下次不重复卡在慢接口上
                    _cache_set(cache_path, key, entry)
            matrix[(a["poi_id"], b["poi_id"])] = entry
            matrix[(b["poi_id"], a["poi_id"])] = entry
    return matrix
