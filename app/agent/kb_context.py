"""知识点匹配上下文：城市特色词条命中 + 行程日期节假日/寒暑假检查 + 城市景点库（收录/示例）。"""
from __future__ import annotations

from app.knowledge.base import (
    find_holiday_overlap,
    get_city_spots,
    get_reference_spots,
    match_city_terms,
)


def build_kb_context(constraints: dict, user_text: str = "") -> dict:
    """按城市 + 用户原话匹配特色词条，按出发日期检查假期重叠，并读取城市景点库。

    - 有收录的城市：kb["spots"] 非空，景点直接进候选（再按名补证据）；
    - 没收录的城市：kb["spots"] 为空，附 kb["examples"]（已收录城市的景点写法）。
    """
    city = (constraints.get("city") or "").strip()
    matched = match_city_terms(city, user_text, limit=5) if city else []
    holiday = {}
    if city and constraints.get("start_date"):
        try:
            holiday = find_holiday_overlap(constraints["start_date"], int(constraints.get("days") or 1))
        except (ValueError, TypeError):
            holiday = {}
    spots = get_city_spots(city) if city else []
    kb = {
        "city": city,
        "matched_terms": [
            {
                "term": t["term"],
                "category": t["category"],
                "aliases": list(t.get("aliases") or []),
                "matched_keyword": t.get("matched_keyword"),
            }
            for t in matched
        ],
        "holiday": holiday,
        "spots": spots,
    }
    if city and not spots:
        examples = get_reference_spots(city)
        if examples:
            kb["examples"] = examples
    return kb


def knowledge_prompt_payload(kb: dict | None) -> dict:
    """裁剪成给抽取提示词用的知识库内容（只作检索线索与写法参考，不是证据）。"""
    kb = kb or {}
    hol = kb.get("holiday") or {}
    out = {
        "matched_terms": [
            {"term": t["term"], "category": t["category"], "matched_keyword": t.get("matched_keyword")}
            for t in (kb.get("matched_terms") or [])
        ],
        "holidays": [
            {"name": h.get("name"), "hit_dates": h.get("hit_dates") or []}
            for h in (hol.get("holidays") or [])
        ],
        "adjust_workdays": hol.get("adjust_workdays") or [],
        "school_breaks": [
            {"name": b.get("name"), "hit_dates": b.get("hit_dates") or []}
            for b in (hol.get("school_breaks") or [])
        ],
    }
    if kb.get("examples"):
        out["examples"] = kb["examples"]
    return out
