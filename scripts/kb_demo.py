r"""知识库第一版演示：城市特色词条匹配 + 节假日/寒暑假日期重叠检查。

直接运行看样例：
    .\.venv\Scripts\python.exe scripts\kb_demo.py
指定查询：
    .\.venv\Scripts\python.exe scripts\kb_demo.py --city 三亚 --text "想喝清补凉"
    .\.venv\Scripts\python.exe scripts\kb_demo.py --start 2027-02-04 --days 2
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.knowledge.base import (
    find_holiday_overlap,
    get_city_terms,
    list_cities,
    match_city_terms,
)


def show_terms(city: str, text: str) -> None:
    hits = match_city_terms(city, text)
    print(f"[词条匹配] {city} · 输入「{text}」→ 命中 {len(hits)} 条")
    for h in hits:
        alias = f"（别名：{'、'.join(h['aliases'])}）" if h.get("aliases") else ""
        print(f"  - {h['term']}（{h['category']}）{alias}  [命中词：{h['matched_keyword']}]")


def show_holidays(start: str, days: int) -> None:
    r = find_holiday_overlap(start, days)
    print(f"[假期检查] {r['start_date']} ~ {r['end_date']}（{r['days']} 天）")
    if not (r["holidays"] or r["adjust_workdays"] or r["school_breaks"]):
        print("  - 未覆盖法定节假日、调休上班日或寒暑假区间")
        return
    for h in r["holidays"]:
        print(f"  - 法定节假日：{h['year']} {h['name']}（{h['start_date']} ~ {h['end_date']}，"
              f"共 {h['days']} 天），命中 {','.join(h['hit_dates'])}")
    for w in r["adjust_workdays"]:
        print(f"  - 调休上班：{w['date']}（{w['reason']}）")
    for b in r["school_breaks"]:
        tag = "大致区间" if b["approximate"] else "区间"
        print(f"  - {b['name']}（{tag} {b['start_md']} ~ {b['end_md']}），命中 {','.join(b['hit_dates'])}；{b['note']}")


def show_samples() -> None:
    cities = list_cities()
    print(f"[词库概览] {len(cities)} 个城市：" +
          "、".join(f"{c}({len(get_city_terms(c))}条)" for c in cities))
    print()
    samples = [
        ("三亚", "想喝清补凉、吃海鲜"),
        ("西安", "想试试肉夹馍和泡馍"),
        ("成都", "带爸妈去吃火锅，想吃兔头"),
        ("深圳", "周末去海边看日落，想吃沙井蚝"),
        ("杭州", "想喝龙井茶"),
    ]
    for city, text in samples:
        show_terms(city, text)
        print()
    for start, days in [("2026-12-31", 3), ("2027-02-04", 2), ("2026-07-10", 2),
                        ("2027-01-31", 2), ("2026-12-19", 2)]:
        show_holidays(start, days)
        print()


def main() -> None:
    parser = argparse.ArgumentParser(description="静态知识库查询演示")
    parser.add_argument("--city", help="城市，如 深圳 / 三亚")
    parser.add_argument("--text", help="用户说的话，用于匹配城市特色词条")
    parser.add_argument("--start", help="出发日期 YYYY-MM-DD")
    parser.add_argument("--days", type=int, default=1, help="天数（配合 --start）")
    args = parser.parse_args()

    if args.city and args.text is not None:
        show_terms(args.city, args.text)
    if args.start:
        show_holidays(args.start, args.days)
    if not (args.city or args.start):
        show_samples()


if __name__ == "__main__":
    main()
