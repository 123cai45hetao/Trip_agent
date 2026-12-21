"""静态知识库查询：节假日/寒暑假日期重叠检查、城市特色词条匹配、城市景点库。

数据文件：
- knowledge/holidays.json：法定节假日、调休上班日、寒暑假大致区间
- knowledge/city_terms.json：城市特色词条（美食/饮品/文化民俗/玩法体验/街巷/季节特色）
- knowledge/city_spots.json：已收录城市的景点（名称/别名/类别/活动/属性标签/适合人群）
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KNOWLEDGE_DIR = ROOT / "knowledge"
HOLIDAYS_PATH = KNOWLEDGE_DIR / "holidays.json"
CITY_TERMS_PATH = KNOWLEDGE_DIR / "city_terms.json"
CITY_SPOTS_PATH = KNOWLEDGE_DIR / "city_spots.json"


@lru_cache(maxsize=1)
def load_holidays() -> dict:
    """读取节假日与寒暑假表。"""
    return json.loads(HOLIDAYS_PATH.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def load_city_terms() -> dict:
    """读取城市特色词条表。"""
    return json.loads(CITY_TERMS_PATH.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def load_city_spots() -> dict:
    """读取城市景点库，返回 {城市: [景点, ...]}；文件不存在或为空时返回 {}。"""
    if not CITY_SPOTS_PATH.exists():
        return {}
    data = json.loads(CITY_SPOTS_PATH.read_text(encoding="utf-8"))
    mapping = data.get("cities") if isinstance(data, dict) and isinstance(data.get("cities"), dict) else data
    if not isinstance(mapping, dict):
        return {}
    return {k: v for k, v in mapping.items() if isinstance(v, list)}


def list_cities() -> list[str]:
    """返回已有词条的城市名列表。"""
    return list(load_city_terms().get("cities", {}))


def _norm_city(city: str) -> str:
    c = (city or "").strip()
    if len(c) > 2 and c.endswith("市"):
        c = c[:-1]
    return c


def get_city_spots(city: str) -> list[dict]:
    """按城市取已收录的景点列表；该城市未收录返回空列表。"""
    return list(load_city_spots().get(_norm_city(city), []))


def get_reference_spots(target_city: str, limit: int = 6) -> dict | None:
    """未收录城市：取一个已收录城市的景点当 few-shot 示例（优先广州）。"""
    mapping = load_city_spots()
    cities = [c for c, v in mapping.items() if v]
    if not cities:
        return None
    ref_city = "广州" if "广州" in cities else sorted(cities)[0]
    spots = []
    for s in mapping[ref_city][:limit]:
        spots.append({
            "name": s.get("name"),
            "category": s.get("category"),
            "activities": list(s.get("activities") or []),
            "tags": list(s.get("tags") or []),
            "best_for": list(s.get("best_for") or []),
        })
    return {
        "reference_city": ref_city,
        "instruction": f"参考以下{ref_city}的景点的选择方法，挑选{target_city}的若干条景点。",
        "spots": spots,
    }


def get_city_terms(city: str) -> list[dict]:
    """按城市取全部特色词条（兼容“深圳市”这类写法）。"""
    return list(load_city_terms().get("cities", {}).get(_norm_city(city), []))


def match_city_terms(city: str, text: str, limit: int = 5) -> list[dict]:
    """按词条名或近义词在文本中是否出现来匹配，命中项附 matched_keyword。

    不做向量化，不调模型；无命中返回空列表。
    """
    source = (text or "").lower()
    if not source or limit <= 0:
        return []
    hits = []
    for item in get_city_terms(city):
        keys = [item["term"], *(item.get("aliases") or [])]
        matched = next((k for k in keys if k and k.lower() in source), None)
        if matched:
            hits.append({**item, "matched_keyword": matched})
            if len(hits) >= limit:
                break
    return hits


def _iter_dates(start_date: str, days: int) -> list[date]:
    d = date.fromisoformat(start_date)
    n = max(1, int(days))
    return [d + timedelta(days=i) for i in range(n)]


def _md(d: date) -> str:
    return f"{d.month:02d}-{d.day:02d}"


def _in_md_range(md: str, start_md: str, end_md: str) -> bool:
    """判断 MM-DD 是否落在区间内，允许跨年区间（如 12-25 到 01-05）。"""
    if start_md <= end_md:
        return start_md <= md <= end_md
    return md >= start_md or md <= end_md


def find_holiday_overlap(start_date: str, days: int) -> dict:
    """检查行程日期覆盖到的法定节假日、调休上班日与寒暑假。

    返回：
    - holidays: 命中的法定节假日（含 hit_dates）
    - adjust_workdays: 行程中遇到调休上班的日期
    - school_breaks: 命中的寒暑假大致区间（approximate=True，仅作参考）
    """
    dates = _iter_dates(start_date, days)
    day_strs = [d.isoformat() for d in dates]
    data = load_holidays()

    holidays, adjust_workdays = [], []
    seen_hol, seen_work = set(), set()
    for h in data.get("holidays", []):
        hit = [ds for ds in day_strs if h["start_date"] <= ds <= h["end_date"]]
        key = (h["year"], h["name"])
        if hit and key not in seen_hol:
            seen_hol.add(key)
            holidays.append({
                "year": h["year"],
                "name": h["name"],
                "start_date": h["start_date"],
                "end_date": h["end_date"],
                "days": h["days"],
                "hit_dates": hit,
            })
        for wd in h.get("workdays") or []:
            if wd in day_strs and wd not in seen_work:
                seen_work.add(wd)
                adjust_workdays.append({"date": wd, "reason": f"{h['name']}调休上班"})

    school_breaks = []
    for b in data.get("school_breaks", []):
        hit = [ds for d, ds in zip(dates, day_strs) if _in_md_range(_md(d), b["start_md"], b["end_md"])]
        if hit:
            school_breaks.append({
                "name": b["name"],
                "start_md": b["start_md"],
                "end_md": b["end_md"],
                "approximate": bool(b.get("approximate", True)),
                "hit_dates": hit,
                "note": b.get("note", ""),
            })

    return {
        "start_date": day_strs[0],
        "end_date": day_strs[-1],
        "days": len(day_strs),
        "holidays": holidays,
        "adjust_workdays": sorted(adjust_workdays, key=lambda x: x["date"]),
        "school_breaks": school_breaks,
    }
