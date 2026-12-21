"""预算估算：餐饮与市内交通按固定标准计算，门票和住宿标为未核实、不计入合计。"""
MEALS_PER_PERSON_PER_DAY = 120   # 元
TRANSIT_FARE_PER_RIDE = 5        # 元/人次
DEFAULT_PERSONS_WHEN_NOT_SOLO = 2


def build_budget(route_result: dict, constraints: dict) -> dict:
    """根据时间轴与约束生成预算摘要。"""
    days = route_result.get("days") or []
    n_days = len(days)
    party = constraints.get("party")
    persons = 1 if party == "solo" else DEFAULT_PERSONS_WHEN_NOT_SOLO

    transit_legs = 0
    spot_count = 0
    for d in days:
        for it in d.get("items") or []:
            if it.get("kind", "spot") != "spot" or it.get("segment") == "continue":
                continue
            spot_count += 1
            mode = it.get("travel_mode") or ""
            if "地铁/公交" in mode:
                transit_legs += 1
        ret = d.get("return_leg") or {}
        if "地铁/公交" in (ret.get("mode") or ""):
            transit_legs += 1

    meals = persons * n_days * MEALS_PER_PERSON_PER_DAY
    transit = transit_legs * TRANSIT_FARE_PER_RIDE * persons
    estimated_total = meals + transit
    budget_total = constraints.get("budget_total")
    remaining = (budget_total - estimated_total) if isinstance(budget_total, int) else None
    over_budget = remaining is not None and remaining < 0
    nights = max(0, n_days - 1)

    items = [
        {"category": "餐饮", "amount": meals,
         "note": f"按 {persons} 人 × {n_days} 天 × {MEALS_PER_PERSON_PER_DAY} 元/天估算"},
        {"category": "市内交通", "amount": transit,
         "note": f"{transit_legs} 段地铁/公交 × {TRANSIT_FARE_PER_RIDE} 元/人 × {persons} 人；步行段不计"},
        {"category": "门票", "amount": None,
         "note": f"{spot_count} 个景点票价均未核实，未计入"},
        {"category": "住宿", "amount": None,
         "note": (f"{nights} 晚住宿价格未核实，未计入" if nights > 0 else "当天往返，无需住宿")},
    ]

    warnings = []
    warnings.append(f"{spot_count} 个景点门票、{nights} 晚住宿价格未核实，当前估算只含餐饮与市内交通，不是整趟总花费")
    if over_budget:
        warnings.append(f"仅餐饮和市内交通估算就已超出预算 {abs(remaining)} 元")

    assumptions = [
        f"餐饮按 {MEALS_PER_PERSON_PER_DAY} 元/人/天估算",
        f"地铁/公交按 {TRANSIT_FARE_PER_RIDE} 元/人次估算",
        (f"同行人数按 {persons} 人计" if party == "solo" else
         f"同行人数未明确，按 {persons} 人估算"),
    ]
    return {
        "currency": "CNY",
        "persons": persons,
        "budget_total": budget_total,
        "estimated_total": estimated_total,
        "remaining_vs_budget": remaining,
        "over_budget": over_budget,
        "items": items,
        "warnings": warnings,
        "assumptions": assumptions,
    }
