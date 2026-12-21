"""点对点真实路线矩阵：腾讯路线规划 + SQLite 缓存 + 限流重试 + 失败降级估算。"""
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


def _connect(cache_path: Path) -> sqlite3.Connection:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(cache_path))
    conn.execute(
        "CREATE TABLE IF NOT EXISTS route_cache ("
        "cache_key TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at REAL NOT NULL)"
    )
    return conn


def _cache_get(cache_path: Path | None, key: str, ttl_days: int) -> dict | None:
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
    if time.time() - float(updated_at) > ttl_days * 86400:
        return None
    try:
        return json.loads(payload)
    except Exception:
        return None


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
    retries: int = 2,
    sleeper=time.sleep,
) -> dict[tuple[str, str], dict]:
    """为所有景点两两组合取真实路线耗时，返回 {(poi_id_a, poi_id_b): leg}。

    leg 字段：mode / duration_min / distance_km / source（tencent 或 estimate）/ estimated。
    取不到路线时降级为直线估算并标 estimated=True，不伪装成真实路线。
    """
    if fetcher is None:
        fetcher = fetch_route
    matrix: dict[tuple[str, str], dict] = {}
    if len(spots) < 2:
        return matrix

    last_call = 0.0

    def call_api(use_mode: str, a: dict, b: dict) -> dict | None:
        nonlocal last_call
        wait = last_call + min_interval - time.monotonic()
        if wait > 0:
            sleeper(wait)
        last_call = time.monotonic()
        last = None
        for attempt in range(retries + 1):
            try:
                return fetcher(use_mode, a, b)
            except Exception as e:
                last = e
                if attempt < retries:
                    sleeper(0.5 * (attempt + 1))
        return None

    for i in range(len(spots)):
        for j in range(i + 1, len(spots)):
            a, b = spots[i], spots[j]
            key = _pair_key(mode, a, b)
            entry = _cache_get(cache_path, key, ttl_days)
            if entry is None:
                raw = call_api(mode, a, b)
                if raw is not None:
                    entry = {
                        "mode": mode,
                        "duration_min": int(raw["duration_min"]),
                        "distance_km": round(float(raw["distance_km"]), 1),
                        "source": "tencent",
                        "estimated": False,
                    }
                    _cache_set(cache_path, key, entry)
                else:
                    # 公交算路失败时再试一次步行（沿用旧版降级思路）
                    raw = call_api("walk", a, b) if mode != "walk" else None
                    if raw is not None:
                        entry = {
                            "mode": "walk",
                            "duration_min": int(raw["duration_min"]),
                            "distance_km": round(float(raw["distance_km"]), 1),
                            "source": "tencent",
                            "estimated": False,
                        }
                    else:
                        km = distance_km(a, b)
                        _, minutes = leg_estimate(km)
                        entry = {
                            "mode": mode,
                            "duration_min": minutes,
                            "distance_km": round(km, 1),
                            "source": "estimate",
                            "estimated": True,
                        }
            matrix[(a["poi_id"], b["poi_id"])] = entry
            matrix[(b["poi_id"], a["poi_id"])] = entry
    return matrix
