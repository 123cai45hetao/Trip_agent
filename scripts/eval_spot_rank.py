"""候选池排序离线评测（确定性，不调 LLM / 不耗额度）。

对比两种取 15 个景点的方式：
- baseline：按知识库原顺序取前 15 个（v0.1 现状）
- ranked：按必去 > 人群 > 兴趣规则排序后取前 15 个（v0.2 A）

固定 16 条需求样本，输出每条命中的人群卡数、兴趣卡数、必去是否在列、新增景点数。

用法：
    python scripts/eval_spot_rank.py --mode baseline --out baseline.json
    python scripts/eval_spot_rank.py --mode ranked   --out ranked.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.agent import spot_rank  # noqa: E402
from app.knowledge.base import get_city_spots  # noqa: E402

LIMIT = spot_rank.SPOT_LIMIT

CASES = [
    {"id": "E01", "city": "杭州", "party": "solo", "interests": [], "must_go": [], "days": 2},
    {"id": "E02", "city": "杭州", "party": "family_elders", "interests": [], "must_go": [], "days": 2},
    {"id": "E03", "city": "杭州", "party": "family_kids", "interests": ["自然风光", "亲子"], "must_go": [], "days": 2},
    {"id": "E04", "city": "杭州", "party": "couple", "interests": ["拍照", "美食"], "must_go": [], "days": 2},
    {"id": "E05", "city": "杭州", "party": "friends", "interests": ["徒步"], "must_go": [], "days": 3},
    {"id": "E06", "city": "成都", "party": "family_elders", "interests": [], "must_go": [], "days": 2},
    {"id": "E07", "city": "成都", "party": "friends", "interests": ["美食", "夜景"], "must_go": [], "days": 3},
    {"id": "E08", "city": "成都", "party": "family_kids", "interests": ["亲子"], "must_go": [], "days": 2},
    {"id": "E09", "city": "成都", "party": "solo", "interests": [], "must_go": [], "days": 2},
    {"id": "E10", "city": "西安", "party": "family_elders", "interests": ["人文历史"], "must_go": [], "days": 3},
    {"id": "E11", "city": "西安", "party": "solo", "interests": [], "must_go": [], "days": 2},
    {"id": "E12", "city": "三亚", "party": "couple", "interests": ["海景", "拍照"], "must_go": [], "days": 3},
    {"id": "E13", "city": "三亚", "party": "family_kids", "interests": ["海景", "亲子"], "must_go": [], "days": 3},
    {"id": "E14", "city": "杭州", "party": "family_kids", "interests": ["博物馆"], "must_go": ["岳王庙"], "days": 2},
    {"id": "E15", "city": "上海", "party": "friends", "interests": ["购物", "夜景"], "must_go": [], "days": 2},
    {"id": "E16", "city": "青岛", "party": "friends", "interests": ["海景", "美食"], "must_go": [], "days": 2},
]


def pick(city_spots: list[dict], constraints: dict, mode: str) -> list[dict]:
    if mode == "baseline":
        return city_spots[:LIMIT]
    return spot_rank.rank_spots(city_spots, constraints)[:LIMIT]


def evaluate(mode: str) -> dict:
    rows = []
    for case in CASES:
        spots = get_city_spots(case["city"])
        picked = pick(spots, case, mode)
        idx_of = {s["name"]: i for i, s in enumerate(spots)}
        party = case["party"]
        interests = case["interests"]
        party_hits = sum(1 for s in picked if party in (s.get("best_for") or []))
        interest_hits = sum(
            1 for s in picked
            if any(spot_rank._interest_hit(s, it) for it in interests)
        )
        new_in = sum(1 for s in picked if idx_of.get(s["name"], 0) >= LIMIT)
        must_in = all(
            any(spot_rank.is_must_go(s, [m]) for s in picked)
            for m in case["must_go"]
        ) if case["must_go"] else True
        rows.append({
            "id": case["id"], "city": case["city"], "party": party,
            "interests": interests, "must_go": case["must_go"],
            "picked": [s["name"] for s in picked],
            "party_hits": party_hits, "interest_hits": interest_hits,
            "new_in": new_in, "must_in": must_in,
        })
    summary = {
        "cases": len(rows),
        "party_hits": sum(r["party_hits"] for r in rows),
        "interest_hits": sum(r["interest_hits"] for r in rows),
        "interest_cases": sum(1 for r in rows if r["interests"]),
        "new_in": sum(r["new_in"] for r in rows),
        "must_total": sum(1 for r in rows if r["must_go"]),
        "must_in": sum(1 for r in rows if r["must_go"] and r["must_in"]),
    }
    return {"mode": mode, "summary": summary, "rows": rows}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["baseline", "ranked"], required=True)
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    result = evaluate(args.mode)
    s = result["summary"]
    print(f"mode={args.mode}")
    print(f"cases={s['cases']} 人群命中卡数={s['party_hits']} 兴趣命中卡数={s['interest_hits']} "
          f"(兴趣样本 {s['interest_cases']} 条) 新增景点入列={s['new_in']} "
          f"必去在列={s['must_in']}/{s['must_total']}")
    for r in result["rows"]:
        print(f"  {r['id']} {r['city']} {r['party']:13} 兴趣={','.join(r['interests']) or '-':8} "
              f"人群{r['party_hits']:2} 兴趣{r['interest_hits']:2} 新增{r['new_in']:2} "
              f"必去={'Y' if r['must_in'] else 'N'}")
    if args.out:
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        print("written:", args.out)


if __name__ == "__main__":
    main()
