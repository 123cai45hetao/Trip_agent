"""第四步：分天、排序并生成每天时间轴（纯计算，不调用模型与外部接口）。

读取 data/dev/select_result.json 与 research_result.json，结果保存到 data/dev/route_result.json。
"""
import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.solver.matrix import build_travel_matrix
from app.solver.route import build_day, choose_lodging, split_days

RESEARCH_PATH = ROOT / "data" / "dev" / "research_result.json"
SELECT_PATH = ROOT / "data" / "dev" / "select_result.json"
OUT_PATH = ROOT / "data" / "dev" / "route_result.json"


def main() -> None:
    if not RESEARCH_PATH.exists() or not SELECT_PATH.exists():
        print("缺少 data/dev/research_result.json 或 select_result.json，请先运行前面步骤")
        return

    research = json.loads(RESEARCH_PATH.read_text(encoding="utf-8"))
    selected = json.loads(SELECT_PATH.read_text(encoding="utf-8"))
    c = selected["constraints"]
    picks = selected.get("picks") or []

    cand_by_id = {x["poi_id"]: x for x in research.get("candidates", []) if x.get("verified")}
    spots = []
    for rank, p in enumerate(picks):
        cand = cand_by_id.get(p["poi_id"])
        assert cand, f"选中的点不在已核实候选里: {p['poi_id']}"
        spots.append({
            "poi_id": p["poi_id"],
            "name": cand["name"],
            "lng": cand["lng"],
            "lat": cand["lat"],
            "category": cand.get("category"),
            "selection_rank": rank,
            "reason": p["reason"],
            "evidence_ids": p["evidence_ids"],
        })

    n_days = int(c.get("days") or 1)
    groups = split_days(spots, n_days)

    if c.get("start_date"):
        d0 = date.fromisoformat(c["start_date"])
        dates = [(d0 + timedelta(days=i)).isoformat() for i in range(len(groups))]
    else:
        dates = [None] * len(groups)

    anchor = None
    if len(groups) > 1:
        anchor = choose_lodging(research.get("lodgings") or [], spots)
    route_points = list(spots) + ([anchor] if anchor else [])
    try:
        matrix = build_travel_matrix(route_points, mode="transit")
    except Exception:
        matrix = {}

    days = []
    last = len(groups) - 1
    for i, group in enumerate(groups):
        if anchor is None or last == 0:
            s_anchor = e_anchor = None
        elif i == 0:
            s_anchor, e_anchor = None, anchor          # 第 1 天：先去景点，晚上到住宿
        elif i == last:
            s_anchor, e_anchor = anchor, None          # 最后 1 天：从住宿出发，到最后一个景点结束
        else:
            s_anchor, e_anchor = anchor, anchor        # 中间天：住宿出发并回住宿
        plan = build_day(group, start_time="09:30", matrix=matrix,
                         start_anchor=s_anchor, end_anchor=e_anchor,
                         no_evening=(c.get("party") or "") in ("family_kids", "family_elders"))
        days.append({"day": i + 1, "date": dates[i], **plan})

    totals = {
        "spot_count": len(spots),
        "total_km": round(sum(d["total_km"] for d in days), 1),
        "total_travel_min": sum(d["total_travel_min"] for d in days),
    }
    result = {
        "generated_at": date.today().isoformat(),
        "constraints": c,
        "lodging": ({"poi_id": anchor.get("poi_id"), "name": anchor.get("name"),
                     "address": anchor.get("address")} if anchor else None),
        "assumptions": [
            ("多天行程：第 1 天先去景点、晚上到住宿；中间天从住宿出发并回住宿；"
             "最后一天从住宿出发、到最后一个景点结束（住宿取已核实推荐里离景点群较近的一家）"
             if anchor else ("当天往返，路线从第一个景点开始、到最后一个景点结束" if n_days <= 1
                            else "没找到已核实的住宿，先按第一个景点出发、最后一个景点结束")),
            ("每天 09:30 开始（第 1 天从第一个景点开始，其余天从住宿出发）"
             if anchor else "每天 09:30 开始"),
            "分天：按经度从西到东排序后按天均分（位置相近的同一天）",
            "交通优先用腾讯路线规划的真实耗时与距离（本地缓存 7 天）；取不到时才用直线估算并标注",
            "停留时长按景点分类默认值；开放时间、预约、费用未在此步计算",
        ],
        "days": days,
        "totals": totals,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    for d in days:
        date_txt = d["date"] or "日期未定"
        n_spots = sum(1 for it in d["items"]
                      if it.get("kind", "spot") == "spot" and it.get("segment") != "continue")
        print(f"\n第 {d['day']} 天 · {date_txt} · {d['start_time']} 开始 → {d['end_time']} 结束"
              f"（{n_spots} 个点，路上约 {d['total_travel_min']} 分钟 / {d['total_km']} km）")
        anchor = d.get("start_anchor") or {}
        if anchor.get("name"):
            print(f"  从住宿出发：{anchor.get('name')}（{anchor.get('address') or '地址未核实'}）")
        first_spot = True
        for it in d["items"]:
            if it.get("kind") in ("lunch", "dinner"):
                print(f"    🍚 {it['name']} {it['arrive']}–{it['leave']}")
                continue
            if it.get("segment") == "continue":
                print(f"  {it['arrive']}–{it['leave']}  {it['name']}（续，再停留 {it['stay_min']} 分钟）")
                continue
            if it.get("travel_mode"):
                label = "住宿过来" if first_spot else "上一站"
                print(f"    ↓ {label}：{it['travel_mode']} 约 {it['travel_min']} 分钟 · {it['travel_km']} km")
            print(f"  {it['arrive']}–{it['leave']}  {it['name']}（停留 {it['stay_min']} 分钟）"
                  f"  [{'、'.join(it['evidence_ids'])}]")
            print(f"            理由：{it['reason']}")
            first_spot = False
        if d.get("unplaced"):
            print(f"    ! 未排进 19:00 前：{'、'.join(d['unplaced'])}")
        ret = d.get("return_leg") or {}
        if ret:
            ret_label = "前往住宿" if not d.get("start_anchor") else "回住宿"
            print(f"    ↓ {ret_label}：{ret['mode']} 约 {ret['travel_min']} 分钟 · {ret['travel_km']} km，约 {ret['arrive']} 到")
    print(f"\n合计：{totals['spot_count']} 个景点，路上约 {totals['total_travel_min']} 分钟，"
          f"路程约 {totals['total_km']} km")
    print(f"[已保存] {OUT_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
