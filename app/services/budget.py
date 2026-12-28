"""预算估算：餐饮与市内交通按固定标准计算；门票/住宿默认为未核实不计入，
用户在结果页手填后按填写金额计入并备注“您已填写的”。
"""

MEALS_PER_PERSON_PER_DAY = 120   # 元
TRANSIT_FARE_PER_RIDE = 5        # 元/人次
DEFAULT_PERSONS_WHEN_NOT_SOLO = 2


def _manual_amount(value) -> int | None:
    """用户手填金额：只认 0 以上的有限数字，其余当没填。"""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number < 0 or number > 1_000_000:  # NaN / 负数 / 离谱值
        return None
    return int(round(number))


def build_budget(route_result: dict, constraints: dict, manual_costs: dict | None = None) -> dict:
    """根据时间轴与约束生成预算摘要。

    manual_costs（P6 结果页手填）：
    - tickets: {poi_id: 元}，按**当前行程里**的景点计；已删掉的景点自动不再计入；
    - lodging: 元，住宿**一次付清总价**（不乘晚数）。
    手填项按填写金额计入 estimated_total，备注标“您已填写的”；未填的仍按未核实、不计入。
    """
    days = route_result.get("days") or []
    n_days = len(days)
    party = constraints.get("party")
    persons = 1 if party == "solo" else DEFAULT_PERSONS_WHEN_NOT_SOLO

    transit_legs = 0
    spot_count = 0
    spot_ids: list[str] = []
    for d in days:
        for it in d.get("items") or []:
            if it.get("kind", "spot") != "spot" or it.get("segment") == "continue":
                continue
            spot_count += 1
            if it.get("poi_id"):
                spot_ids.append(str(it["poi_id"]))
            mode = it.get("travel_mode") or ""
            if "地铁/公交" in mode:
                transit_legs += 1
        ret = d.get("return_leg") or {}
        if "地铁/公交" in (ret.get("mode") or ""):
            transit_legs += 1

    manual = manual_costs if isinstance(manual_costs, dict) else {}
    raw_tickets = manual.get("tickets") if isinstance(manual.get("tickets"), dict) else {}
    ticket_sum = 0
    ticket_filled = 0
    for pid in spot_ids:
        amount = _manual_amount(raw_tickets.get(pid))
        if amount is not None:
            ticket_filled += 1
            ticket_sum += amount
    lodging_amount = _manual_amount(manual.get("lodging"))

    meals = persons * n_days * MEALS_PER_PERSON_PER_DAY
    transit = transit_legs * TRANSIT_FARE_PER_RIDE * persons
    estimated_total = meals + transit + ticket_sum + (lodging_amount or 0)
    budget_total = constraints.get("budget_total")
    remaining = (budget_total - estimated_total) if isinstance(budget_total, int) else None
    over_budget = remaining is not None and remaining < 0
    nights = max(0, n_days - 1)

    if ticket_filled:
        ticket_note = f"您已填写的 {ticket_filled} 个景点门票"
        if spot_count > ticket_filled:
            ticket_note += f"（还有 {spot_count - ticket_filled} 个未填）"
    else:
        ticket_note = f"{spot_count} 个景点票价均未核实，未计入"

    if lodging_amount is not None:
        lodging_note = "您已填写的住宿总价（一次付清，不乘晚数）"
    elif nights > 0:
        lodging_note = f"{nights} 晚住宿价格未核实，未计入"
    else:
        lodging_note = "当天往返，无需住宿"

    items = [
        {"category": "餐饮", "amount": meals,
         "note": f"按 {persons} 人 × {n_days} 天 × {MEALS_PER_PERSON_PER_DAY} 元/天估算"},
        {"category": "市内交通", "amount": transit,
         "note": f"{transit_legs} 段地铁/公交 × {TRANSIT_FARE_PER_RIDE} 元/人 × {persons} 人；步行段不计"},
        {"category": "门票", "amount": ticket_sum if ticket_filled else None, "note": ticket_note},
        {"category": "住宿", "amount": lodging_amount, "note": lodging_note},
    ]

    warnings = []
    missing_parts = []
    if spot_count > ticket_filled:
        missing_parts.append(f"{spot_count - ticket_filled} 个景点门票")
    if lodging_amount is None and nights > 0:
        missing_parts.append(f"{nights} 晚住宿")
    if not ticket_filled and lodging_amount is None and nights <= 0:
        # 单天且啥都没填：保持旧提示口径，提醒不算整趟花费
        warnings.append(f"{spot_count} 个景点门票价格未核实，当前估算只含餐饮与市内交通，不是整趟总花费")
    elif missing_parts:
        warnings.append("、".join(missing_parts) + "价格未核实，未计入估算")
    if over_budget:
        warnings.append(f"估算花费已超出预算 {abs(remaining)} 元")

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
