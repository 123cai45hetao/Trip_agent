"""检索结果短期缓存（SQLite）：博查网页结果 + 腾讯地点检索结果。

P5 提速/省额度：同城同景点重复请求不再重复打外部接口。
- 开关：环境变量 TRIPICK_SEARCH_CACHE=off/0/false/no 关闭；默认开启。
- 路径：TRIPICK_SEARCH_CACHE_PATH，默认 data/search_cache.sqlite。
- 失败异常不缓存；空结果用更短 TTL（避免把一次空结果记太久）。
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CACHE_PATH = ROOT / "data" / "search_cache.sqlite"

_CREATE = (
    "CREATE TABLE IF NOT EXISTS search_cache ("
    "cache_key TEXT PRIMARY KEY, payload TEXT NOT NULL, expires_at REAL NOT NULL)"
)


def enabled() -> bool:
    raw = os.environ.get("TRIPICK_SEARCH_CACHE", "1").strip().lower()
    return raw not in ("0", "off", "false", "no")


def cache_path() -> Path:
    raw = os.environ.get("TRIPICK_SEARCH_CACHE_PATH", "").strip()
    return Path(raw) if raw else DEFAULT_CACHE_PATH


def _connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=5.0)
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute(_CREATE)
    return conn


def get(key: str) -> object | None:
    """命中返回缓存值（可能为空列表）；未命中/过期/读失败返回 None。"""
    try:
        with _connect(cache_path()) as conn:
            row = conn.execute(
                "SELECT payload, expires_at FROM search_cache WHERE cache_key = ?", (key,)
            ).fetchone()
    except Exception:
        return None
    if not row:
        return None
    payload, expires_at = row
    try:
        if float(expires_at) <= time.time():
            return None
        return json.loads(payload)
    except Exception:
        return None


def set(key: str, value: object, ttl_seconds: float) -> None:  # noqa: A001 - 模块内 API 名
    """写入缓存；ttl<=0 不写，任何异常静默忽略（缓存坏了不能拖垮主流程）。"""
    if ttl_seconds <= 0:
        return
    try:
        with _connect(cache_path()) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO search_cache (cache_key, payload, expires_at) "
                "VALUES (?, ?, ?)",
                (key, json.dumps(value, ensure_ascii=False), time.time() + float(ttl_seconds)),
            )
    except Exception:
        pass
