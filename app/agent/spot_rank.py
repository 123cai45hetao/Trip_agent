"""v0.2 A：收录城市的候选池规则排序（检索前的 15 个名额怎么分）。

背景：知识库扩到每城 25 个景点，但下游两个上限没变——
补证据 `MAX_KB_EVIDENCE = 30`（每景点 2 条 → 15 个景点）、
腾讯核实 `MAX_VERIFY_CANDIDATES = 15`。
不排序的话，永远是 JSON 里靠前的 15 个占满名额，新增的 10 个进不了候选池。

规则（纯规则、可解释，不用向量）：
1. 必去（must_go）最前：名称或任一别名命中即算，保证必去点不会被排序挤掉；
2. 人群（party）命中 best_for 加分；
3. 兴趣（interests）命中卡片 tags / 类别加分；
4. 同分保持知识库原顺序（原前 15 个是人工挑的头部景点，不另造热度数据）。

开关：环境变量 TRIPICK_SPOT_RANK=off（0 / false / no）时按原顺序取前 15，可一键回退。
"""
from __future__ import annotations

import os

# 与 research.MAX_KB_EVIDENCE // research.KB_PER_SPOT_RESULTS、
# research.MAX_VERIFY_CANDIDATES 对齐（tests/test_spot_rank.py 断言三者一致）。
SPOT_LIMIT = 15

MUST_WEIGHT = 1000
PARTY_WEIGHT = 8
INTEREST_WEIGHT = 4

# 兴趣枚举（PARSE 抽出的 14 个）→ 卡片 tags
INTEREST_TAGS: dict[str, tuple[str, ...]] = {
    "海景": ("海景",),
    "自然风光": ("自然", "山景"),
    "人文历史": ("历史", "人文", "宗教", "世界遗产", "建筑"),
    "博物馆": ("博物馆",),
    "美食": ("美食", "夜市", "市井", "烟火气"),
    "夜景": ("夜景", "网红"),
    "徒步": ("徒步", "山景"),
    "古镇": ("古镇", "古城"),
    "艺术": ("文艺", "艺术", "文创"),
    "亲子": ("亲子", "动物", "互动", "科技"),
    "游乐园": ("游乐园", "主题乐园", "刺激"),
    "购物": ("购物", "商业"),
    "拍照": ("出片", "网红"),
    "演出": ("演出",),
}

# 兴趣枚举 → 卡片类别（tags 没覆盖到的少数情况）
INTEREST_CATS: dict[str, tuple[str, ...]] = {
    "博物馆": ("博物馆", "科技馆"),
    "游乐园": ("游乐场",),
    "艺术": ("文创园",),
    "海景": ("海滩",),
}


def ranking_enabled() -> bool:
    """候选排序开关，默认开；TRIPICK_SPOT_RANK=off/0/false/no 关回原顺序。"""
    raw = os.environ.get("TRIPICK_SPOT_RANK", "1").strip().lower()
    return raw not in ("0", "off", "false", "no")


def is_must_go(spot: dict, must_go: list[str] | None) -> bool:
    """景点名或别名命中用户点名的必去点（双向包含，容忍用户说简称）。"""
    names = [str(spot.get("name") or "").strip()]
    names += [str(a).strip() for a in (spot.get("aliases") or [])]
    for m in must_go or []:
        m = str(m or "").strip()
        if not m:
            continue
        for n in names:
            if n and (m in n or n in m):
                return True
    return False


def _interest_hit(spot: dict, interest: str) -> bool:
    tags = {str(t) for t in (spot.get("tags") or [])}
    cat = str(spot.get("category") or "")
    if tags & set(INTEREST_TAGS.get(interest, ())):
        return True
    return cat in INTEREST_CATS.get(interest, ())


def score_spot(spot: dict, constraints: dict | None) -> int:
    """按 必去 > 人群 > 兴趣 打分；只依赖卡片和本轮约束，结果确定。"""
    c = constraints or {}
    score = 0
    if is_must_go(spot, c.get("must_go")):
        score += MUST_WEIGHT
    party = c.get("party")
    if party and party in (spot.get("best_for") or []):
        score += PARTY_WEIGHT
    for interest in c.get("interests") or []:
        if interest in INTEREST_TAGS or interest in INTEREST_CATS:
            if _interest_hit(spot, interest):
                score += INTEREST_WEIGHT
    return score


def rank_spots(spots: list[dict] | None, constraints: dict | None) -> list[dict]:
    """按规则排序（稳定：同分保持原顺序）。"""
    items = list(spots or [])
    scored = [(score_spot(s, constraints), i, s) for i, s in enumerate(items)]
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [s for _, _, s in scored]


def spots_for_research(spots: list[dict] | None, constraints: dict | None,
                       limit: int | None = None) -> list[dict]:
    """返回本轮要去补证据/核实的景点（最多 limit 个，默认 SPOT_LIMIT）。"""
    items = list(spots or [])
    if not items:
        return []
    k = SPOT_LIMIT if limit is None else max(1, int(limit))
    if not ranking_enabled():
        return items[:k]
    return rank_spots(items, constraints)[:k]
