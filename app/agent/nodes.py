"""LangGraph 节点函数：抽条件、追问、知识库匹配、检索核实、选点、排程、输出、反馈重选。"""
from __future__ import annotations

import json
import math
import re
import time
from datetime import date, timedelta
from string import Template

from langgraph.types import interrupt

from app.agent import city_check, llm, research, selecting, spot_rank
from app.agent.constraints import (
    FIELD_LABELS,
    MAX_CLARIFY_ROUNDS,
    NO_BUDGET_CUES,
    SLOT_QUESTIONS,
    compute_missing,
    dedupe,
    derive_pace,
    extract_future_date,
    extract_relative_date,
    has_date_cue,
    merge_constraints,
    resolve_after_max_rounds,
    sanitize_constraints,
    sanitize_text,
)
from app.agent.kb_context import build_kb_context, knowledge_prompt_payload
from app.agent.prompts import get_prompt
from app.agent.state import TripState
from app.providers.weather import fetch_daily_forecast
from app.services.budget import build_budget
from app.solver.map_data import build_itinerary_map
from app.solver.matrix import SOLVE_ROUTE_BUDGET_SEC, build_travel_matrix
from app.solver.route import build_day, choose_lodging, split_days

TODAY = date.today().isoformat()
MAX_SOLVE_RETRIES = 2
MAX_RESELECTS = 2

BANNED_REPLY = [
    "节点", "检索", "证据", "模型", "AI", "接口", "数据库", "session",
    "已识别", "未识别", "匹配到", "你选择了", "你认可了", "按你的意思",
    "亲", "宝子", "绝绝子", "天花板", "```", "**",
]


def _last_user_text(state: dict) -> str:
    for m in reversed(state.get("messages") or []):
        if m.get("role") == "user":
            return str(m.get("content") or "").strip()
    return ""


# ==================== 1. 抽条件 / 追问 ====================

def node_parse(state: TripState) -> dict:
    """调 PARSE_PROMPT 抽取/更新约束；缺项由代码重算。"""
    prev = state.get("constraints") or {}
    prev_guess = state.get("city_guess") or None
    prev_suspect = state.get("city_suspect") or None
    raw_text = _last_user_text(state)
    text = sanitize_text(raw_text)
    prior_error = bool(state.get("error"))
    rounds = 0 if prior_error else int(state.get("clarify_round") or 0)

    prompt = Template(get_prompt("PARSE_PROMPT")).substitute(
        today=TODAY,
        constraints_json=json.dumps(prev, ensure_ascii=False),
        user_text=text,
    )
    data = None
    for _ in range(2):
        try:
            candidate = llm.chat_json(prompt, max_tokens=1000)
            if isinstance(candidate, dict) and isinstance(candidate.get("constraints"), dict):
                data = candidate
                break
        except Exception:
            data = None
    if data is None:
        return {
            "stage": "error",
            "error": "parse_failed",
            "clarify_round": rounds,
            "reply": "刚才没太听明白，您可以再说一次想去哪、几天、预算和同行人吗？",
        }

    all_user_text = "\n".join(
        str(m.get("content") or "")
        for m in (state.get("messages") or [])
        if m.get("role") == "user"
    )
    merged = merge_constraints(prev, data.get("constraints") or {})
    # 城市错字确认：用户回复“对/是的”时采用上一轮建议的城市（#4）
    if prev_guess and city_check.is_affirmative(text):
        cur_city = merged.get("city")
        if not cur_city or cur_city == prev_suspect or not city_check.is_known_city(cur_city):
            merged["city"] = prev_guess
    merged, notes = sanitize_constraints(merged, TODAY)

    # 用户从没提过日期说法时，不采信模型自己编的出发日期
    if merged.get("start_date") and not (prev or {}).get("start_date") and not has_date_cue(all_user_text):
        merged["start_date"] = None

    # 模型漏抽/抽错明确日期时用规则兜底（优先看本轮这句，再看全部历史）
    if merged.get("start_date") is None:
        fallback_date = (
            extract_future_date(text, TODAY) or extract_relative_date(text, TODAY)
            or extract_future_date(all_user_text, TODAY) or extract_relative_date(all_user_text, TODAY)
        )
        if fallback_date:
            merged["start_date"] = fallback_date
            # 兜底成功时清掉模型误判日期留下的提示，避免“已经过去”和已填日期互相矛盾
            notes = [n for n in notes if "出发日期" not in n]
    if re.search(r"(预算|总预算)[^，。；\n]{0,8}?[-－负]\s*\d", raw_text) or \
            re.search(r"预算[^，。；\n]{0,6}负数", raw_text):
        if merged.get("budget_total") is not None:
            merged["budget_total"] = None
            notes.append("预算金额不合法，已作废，请重新确认总预算")
    if merged.get("budget_total") is None and any(cue in all_user_text for cue in NO_BUDGET_CUES):
        notes.append("未设预算上限")

    # 城市名校验：疑似错字不直接拿去检索，改为追问确认；用户坚持原写法则放行（#4）
    city_guess_out = None
    city_suspect_out = None
    if merged.get("city"):
        cur_city = merged["city"]
        rejected = prev_suspect if (prev_suspect and cur_city == prev_suspect) else None
        guess = city_check.suggest_city_typo(cur_city, rejected=rejected)
        if guess:
            city_suspect_out = cur_city
            city_guess_out = guess
            merged["city"] = None
            notes.append("城市名可能写错了，先跟你确认")
    elif prev_guess and prev_suspect:
        # 还没拿到城市（例如用户回“不是”后没说新城市）：保留确认上下文，下一次“对”仍可用
        city_guess_out, city_suspect_out = prev_guess, prev_suspect

    merged["pace"] = derive_pace(merged.get("party"))
    assumptions = dedupe(list(state.get("assumptions") or []) + list(data.get("assumptions") or []) + notes)
    assumptions = [a for a in assumptions if not re.search(r"用户未(指定|提到|提及)", str(a))]

    if rounds >= MAX_CLARIFY_ROUNDS:
        merged, assumptions, hard = resolve_after_max_rounds(merged, assumptions)
        if hard:
            return {
                "constraints": merged,
                "assumptions": assumptions,
                "missing": [],
                "clarify_round": rounds,
                "stage": "aborted",
                "error": "missing_after_clarify",
                "reply": "还缺少" + "、".join(FIELD_LABELS[k] for k in hard) +
                         ("这几项" if len(hard) > 1 else "") +
                         "，暂时没法排行程，补充后再发起一次吧。",
            }

    missing = compute_missing(merged, assumptions)
    return {
        "constraints": merged,
        "assumptions": assumptions,
        "missing": missing,
        "clarify_round": rounds,
        "city_guess": city_guess_out,
        "city_suspect": city_suspect_out,
        "error": None,
        "notice": None,
        "feedback": None,
        "excluded_pois": [],
        "locks": [],
        "manual_costs": {},
        "pick_target_override": None,
        "reselect_count": 0,
        "solve_retry_count": 0,
        "diagnostics": None,
        "selected": None,
        "itinerary": None,
        "budget": None,
        "weather": None,
        "warnings": [],
        "research_warnings": [],
        "citations": [],
        "lodgings": [],
        "reply": None,
        "stage": "parse",
    }


def node_clarify(state: TripState) -> dict:
    """中断等待用户补条件（固定追问文案；疑似写错城市时换成确认句）。"""
    missing = state.get("missing") or []
    guess = state.get("city_guess")
    questions = []
    for f in missing:
        text = SLOT_QUESTIONS.get(f, f)
        if f == "city" and guess:
            text = f"没找到这个城市名，您想去的是不是「{guess}」？是的话回复「对」，不是就直接说正确的城市名。"
        questions.append({"field": f, "text": text})
    payload = {
        "round": int(state.get("clarify_round") or 0) + 1,
        "max_rounds": MAX_CLARIFY_ROUNDS,
        "questions": questions,
    }
    answer = interrupt(payload)
    answer = str(answer or "").strip()
    return {
        "messages": [{"role": "user", "content": answer}],
        "clarify_round": int(state.get("clarify_round") or 0) + 1,
        "stage": "clarify",
    }


# ==================== 2. 知识库匹配 ====================

def node_kb_match(state: TripState) -> dict:
    """按城市 + 用户原话匹配特色词条，并按出发日期检查节假日/寒暑假。"""
    c = state.get("constraints") or {}
    user_text = "\n".join(
        str(m.get("content") or "")
        for m in (state.get("messages") or [])
        if m.get("role") == "user"
    )
    kb = build_kb_context(c, user_text)
    return {"kb": kb, "stage": "kb_match"}


# ==================== 3. 检索 / 4. POI 核实 ====================

def _search_failure(queries: list[str], exc: Exception) -> dict:
    """搜索全失败：区分额度/限频与连不上，返回统一错误结构。"""
    msg = str(exc)
    low = msg.lower()
    quota_hit = any(w in msg for w in ("429", "余额", "额度", "欠费", "频率", "超限", "配额")) or \
        any(w in low for w in ("quota", "rate limit", "exceeded", "insufficient"))
    return {
        "search_queries": queries,
        "evidence": [],
        "stage": "error",
        "error": "search_failed",
        "reply": ("网页搜索今天的额度用完了或调用太频繁，先排不了，等额度恢复后再试一次吧。"
                  if quota_hit else "网页搜索暂时连不上，稍后再试一次吧。"),
    }


def _search_report_warnings(report: dict) -> list[str]:
    """把检索报告的“部分失败 / 预算截断”翻译成用户可见的 warning（不静默降级）。"""
    out: list[str] = []
    failed = int(report.get("failed_queries") or 0)
    skipped = int(report.get("skipped_for_budget") or 0)
    if failed:
        out.append(f"网页检索有 {failed} 条没成功，已用拿到的资料继续整理，结果可能不够全。")
    if skipped:
        out.append(f"网页检索耗时较长，还有 {skipped} 条没来得及查，结果可能不够全。")
    return out


def node_research(state: TripState) -> dict:
    """检索与抽取：收录城市的知识库景点全部补证据；未收录城市网页检索后由 LLM 抽候选。住宿另走一路。"""
    c = state.get("constraints") or {}
    kb = state.get("kb") or {}
    city = c.get("city") or ""
    kp = knowledge_prompt_payload(kb)
    kb_spots = kb.get("spots") or []
    research_warnings: list[str] = []

    if kb_spots:
        # 扩库后每城 25 个，但证据上限 30 条 / 腾讯核实 15 个只够 15 个景点：
        # 先按 必去 > 人群 > 兴趣 规则排序取前 15 个再去补证据（见 spot_rank）。
        research_spots = spot_rank.spots_for_research(kb_spots, c)
        queries = research.build_spot_queries(city, research_spots)
        try:
            evidence, by_spot = research.collect_spot_evidence(city, research_spots)
        except Exception as e:
            return _search_failure(queries, e)
        if not evidence:
            return {
                "search_queries": queries,
                "evidence": [],
                "stage": "error",
                "error": "no_evidence",
                "reply": "没搜到这些景点的可用网页资料，先没法定候选，稍后再试一次吧。",
            }
        items = research.kb_candidate_items(research_spots, by_spot)
    else:
        queries = research.build_search_queries(c, kb)
        report: dict = {}
        try:
            evidence = research.collect_evidence(queries, count=3, start_at=1, report=report)
        except Exception as e:
            return _search_failure(queries, e)
        research_warnings += _search_report_warnings(report)
        if not evidence:
            return {
                "search_queries": queries,
                "evidence": [],
                "stage": "error",
                "error": "no_evidence",
                "reply": "没搜到可用的网页资料，先没法定候选，稍后再试一次吧。",
            }
        try:
            items = research.extract_candidates(city, evidence, kp)
        except Exception:
            return {
                "search_queries": queries,
                "evidence": evidence,
                "error": "extract_failed",
                "reply": "这次网页资料没整理出可用的候选景点，先停一下；可以换个说法或稍后再试。",
            }
        if not items:
            return {
                "search_queries": queries,
                "evidence": evidence,
                "error": "no_candidates",
                "reply": "搜到的网页里没整理出可去的景点，换个城市或换个说法再试试吧。",
            }

    lodging_report: dict = {}
    try:
        lodging_evidence = research.collect_evidence(
            research.build_lodging_queries(c), count=3, start_at=len(evidence) + 1, max_items=6,
            report=lodging_report,
        )
        if int(lodging_report.get("failed_queries") or 0) or lodging_report.get("skipped_for_budget"):
            research_warnings.append("住宿线索的网页检索有部分没成功，住宿推荐可能不完整。")
    except Exception:
        lodging_evidence = []
        research_warnings.append("住宿线索没搜到（网页检索失败），这次先不推荐住宿。")
    try:
        lodging_items = research.extract_lodgings(c, lodging_evidence, kp) if lodging_evidence else []
    except Exception:
        lodging_items = []
    return {
        "search_queries": queries,
        "evidence": evidence + lodging_evidence,
        "raw_candidates": items,
        "raw_lodgings": lodging_items,
        "research_warnings": research_warnings,
        "stage": "research",
    }


POI_QUOTA_REPLY = "腾讯地图地点核实今天的额度用完了，现在没法确认景点位置；等额度恢复（明天）再试一次吧。"
POI_RATE_LIMIT_REPLY = "腾讯地图核实请求有点频繁，稍等几秒再试一次吧。"
POI_UNAVAILABLE_REPLY = "腾讯地图暂时用不了，没法确认景点位置，稍后再试一次吧。"


def node_poi_verify(state: TripState) -> dict:
    """用腾讯地点搜索核实景点/住宿是否真实存在；区分额度用完/连不上/确实匹配不到。"""
    c = state.get("constraints") or {}
    city = c.get("city") or ""
    spot_report: dict = {}
    lodge_report: dict = {}
    candidates = research.verify_with_tencent(city, state.get("raw_candidates") or [], report=spot_report)
    lodgings = research.verify_lodgings(city, state.get("raw_lodgings") or [], report=lodge_report)
    update = {"candidates": candidates, "lodgings": lodgings, "stage": "poi_verify"}
    spot_fail_kind = research.verify_failure_kind(spot_report)
    if not any(x.get("verified") for x in candidates):
        if spot_fail_kind == "quota":
            update.update({"error": "poi_verify_quota", "reply": POI_QUOTA_REPLY})
        elif spot_fail_kind:
            update.update({
                "error": "poi_verify_unavailable",
                "reply": POI_RATE_LIMIT_REPLY if spot_fail_kind == "rate_limit" else POI_UNAVAILABLE_REPLY,
            })
        else:
            update.update({
                "error": "no_verified_candidates",
                "reply": "搜到的地点都没能在腾讯地图核实到真实位置，先排不了，换个说法或稍后再试。",
            })
        return update

    warnings = list(state.get("research_warnings") or [])
    if spot_fail_kind:
        if spot_fail_kind == "quota":
            warnings.append("腾讯地图地点核实用完了今天的额度，部分景点没核实完，这次先按已核实的结果排。")
        else:
            failed = int(spot_report.get("failed_calls") or 0)
            warnings.append(f"腾讯地图地点核实有 {failed} 个没查成，部分景点没核实完，这次先按已核实的结果排。")
    if int(lodge_report.get("failed_calls") or 0):
        warnings.append("住宿的腾讯地图核实没全部查成，住宿推荐可能不完整。")
    if len(warnings) != len(state.get("research_warnings") or []):
        update["research_warnings"] = warnings
    return update


# ==================== 5. 选点 ====================

def node_select(state: TripState) -> dict:
    """调 SELECT_PROMPT 选点；反馈重选时带上反馈并排除不要的点；锁定的点必须保留。"""
    c = state.get("constraints") or {}
    evidence = state.get("evidence") or []
    diagnostics = state.get("diagnostics")
    feedback = state.get("feedback")
    locks = [x for x in (state.get("locks") or [])
             if isinstance(x, dict) and x.get("poi_id")]
    lock_ids = {x["poi_id"] for x in locks}
    # 锁定点不参与排除（换一批/点名都不要也不能把锁点踢出候选池）
    excluded = [pid for pid in (state.get("excluded_pois") or []) if pid not in lock_ids]
    pool = selecting.build_pool(state.get("candidates") or [], excluded)
    if not pool:
        return {
            "stage": "error",
            "error": "no_pool",
            "reply": "按你当前的要求，候选里没有能选的地点了；可以重新开始换个条件试试。",
        }

    pool_ids = {p["poi_id"] for p in pool}
    active_locks = [x for x in locks if x["poi_id"] in pool_ids]
    required_ids = [x["poi_id"] for x in active_locks]

    days = int(c.get("days") or 1)
    override = state.get("pick_target_override")
    requested = int(override) if override is not None else max(1, days * selecting.per_day(c.get("party")))
    if diagnostics and not feedback:
        # 排程退回：每退一次目标数 -1（与用户反馈“太赶”一致；下限 1 / 必去点数）
        requested = max(1, requested - (int(state.get("solve_retry_count") or 0) + 1))
    must_go = c.get("must_go") or []
    must_count = sum(
        1 for p in pool if any(m and (m in p["name"] or p["name"] in m) for m in must_go)
    )
    target = max(requested, must_count, len(required_ids))
    target = max(1, min(target, len(pool)))
    shortfall = max(0, requested - target)

    ev = selecting.evidence_for_pool(pool, evidence)
    prompt = selecting.build_prompt(
        constraints=c,
        assumptions=state.get("assumptions") or [],
        pool=pool,
        evidence=ev,
        diagnostics=diagnostics,
        target=target,
        feedback=feedback,
        locks=active_locks,
    )
    used_fallback = False
    extra = {"required_ids": required_ids} if required_ids else {}
    try:
        data = selecting.request_selection(prompt, pool, ev, c, target, **extra)
    except Exception:
        data = selecting.fallback_selection(pool, state.get("candidates") or [], c, target,
                                            required_ids=required_ids)
        used_fallback = data is not None
    if not data:
        return {
            "stage": "error",
            "error": "select_failed",
            "reply": "这次没挑出合适的景点组合，换个条件或重新开始再试一次吧。",
        }

    solve_retry = int(state.get("solve_retry_count") or 0)
    if diagnostics and not feedback:
        solve_retry += 1
    return {
        "selected": {
            "picks": data["picks"],
            "summary": data.get("summary") or "",
            "pick_target": target,
            "shortfall": shortfall,
        },
        "diagnostics": None,
        "feedback": None,
        "solve_retry_count": solve_retry,
        "stage": "select_fallback" if used_fallback else "select",
    }


# ==================== 6. 排程 ====================

def _is_spot_head(it) -> bool:
    """时间轴里的景点主段（被餐点打断时续段 segment=continue 不重复计数）。"""
    if not isinstance(it, dict):
        return True
    return it.get("kind", "spot") == "spot" and it.get("segment") != "continue"


def _day_problem(day: dict) -> str | None:
    items = day.get("items") or []
    spots = [it for it in items if _is_spot_head(it)]
    if day.get("unplaced"):
        return (f"第 {day['day']} 天有 {len(day['unplaced'])} 个景点排不进 19:00 前"
                f"（带娃 / 带爸妈不排晚上）")
    if not spots:
        return f"第 {day['day']} 天没有排到景点"
    end_t = str(day.get("end_time") or "23:59")
    start_t = str(day.get("start_time") or "09:30")
    crossed = end_t < start_t          # _fmt 跨午夜回绕成 00:xx/01:xx，按次日算
    if crossed or end_t > "23:00":
        shown = f"次日 {end_t}" if crossed else end_t
        return f"第 {day['day']} 天到 {shown} 才结束，时间太晚（超过 23:00）"
    if int(day.get("total_travel_min") or 0) > 180:
        return f"第 {day['day']} 天路上要 {day['total_travel_min']} 分钟，太赶（超过 180 分钟）"
    return None


def node_solve(state: TripState) -> dict:
    """调用排程算法生成每天时间轴；不可行时给诊断回退选点。"""
    c = state.get("constraints") or {}
    selected = state.get("selected") or {}
    by_id = {x["poi_id"]: x for x in (state.get("candidates") or []) if x.get("verified")}

    spots = []
    for p in selected.get("picks") or []:
        cand = by_id.get(p.get("poi_id"))
        if not cand:
            continue
        spots.append({
            "poi_id": cand["poi_id"],
            "name": cand["name"],
            "lng": cand["lng"],
            "lat": cand["lat"],
            "category": cand.get("category"),
            "selection_rank": len(spots),
            "reason": p.get("reason") or "",
            "evidence_ids": list(p.get("evidence_ids") or []),
        })
    if not spots:
        return {
            "itinerary": None,
            "stage": "solve",
            "diagnostics": {
                "code": "insufficient_spots",
                "message": "没有可排的已核实景点",
                "suggestions": ["放宽条件或换个城市再试"],
            },
        }

    n_days = int(c.get("days") or 1)
    groups = split_days(spots, n_days)
    # 锁定点放回锁定那天（位置由当天排序算法再定；只保证“在哪天”）
    locks = [x for x in (state.get("locks") or []) if isinstance(x, dict) and x.get("poi_id")]
    if locks:
        if len(groups) < n_days:
            groups = groups + [[] for _ in range(n_days - len(groups))]
        spot_by_id = {s["poi_id"]: s for s in spots}
        for lk in locks:
            try:
                day_no = int(lk.get("day") or 0)
            except (TypeError, ValueError):
                continue
            locked_spot = spot_by_id.get(lk["poi_id"])
            if locked_spot is None or not (1 <= day_no <= len(groups)):
                continue
            for g in groups:
                if locked_spot in g:
                    g.remove(locked_spot)
            groups[day_no - 1].append(locked_spot)
    day_shortage = None
    if len(groups) < n_days:
        day_shortage = f"候选景点只够排 {len(groups)} 天，排不满 {n_days} 天"
    if c.get("start_date"):
        d0 = date.fromisoformat(c["start_date"])
        dates = [(d0 + timedelta(days=i)).isoformat() for i in range(len(groups))]
    else:
        dates = [None] * len(groups)

    anchor = None
    if len(groups) > 1:
        anchor = choose_lodging(state.get("lodgings") or [], spots)
    deadline = time.monotonic() + SOLVE_ROUTE_BUDGET_SEC
    all_points: dict[str, dict] = {}
    all_matrix: dict[tuple[str, str], dict] = {}

    days, issues = [], []
    if day_shortage:
        issues.append(day_shortage)
    last = len(groups) - 1
    no_evening = (c.get("party") or "") in ("family_kids", "family_elders")
    for i, group in enumerate(groups):
        if anchor is None or last == 0:
            s_anchor = e_anchor = None
        elif i == 0:
            s_anchor, e_anchor = None, anchor          # 第 1 天：先去景点，晚上到住宿
        elif i == last:
            s_anchor, e_anchor = anchor, None          # 最后 1 天：从住宿出发，到最后一个景点结束
        else:
            s_anchor, e_anchor = anchor, anchor        # 中间天：住宿出发并回住宿
        # 只算当天需要的点（当天景点 + 当天用到的住宿锚点），不再全景点两两组合
        points = list(group)
        for extra in (s_anchor, e_anchor):
            if extra is not None and all(extra.get("poi_id") != p.get("poi_id") for p in points):
                points.append(extra)
        day_matrix = {}
        if len(points) > 1:
            try:
                day_matrix = build_travel_matrix(points, mode="transit", deadline=deadline)
            except Exception:
                day_matrix = {}
        for p in points:
            if p.get("poi_id"):
                all_points[str(p["poi_id"])] = p
        all_matrix.update(day_matrix)
        plan = build_day(group, start_time="09:30", matrix=day_matrix,
                         start_anchor=s_anchor, end_anchor=e_anchor, no_evening=no_evening)
        day = {"day": i + 1, "date": dates[i], **plan}
        days.append(day)
        problem = _day_problem(day)
        if problem:
            issues.append(problem)

    totals = {
        "spot_count": len(spots),
        "total_km": round(sum(d["total_km"] for d in days), 1),
        "total_travel_min": sum(d["total_travel_min"] for d in days),
    }
    if anchor:
        route_note = ("多天行程：第 1 天先去景点、晚上到住宿；中间天从住宿出发并回住宿；"
                      "最后一天从住宿出发、到最后一个景点结束（住宿取已核实推荐里离景点群较近的一家）")
    elif n_days > 1:
        route_note = "没找到已核实的住宿，先按第一个景点出发、最后一个景点结束"
    else:
        route_note = "当天往返，路线从第一个景点开始、到最后一个景点结束"
    start_note = ("每天 09:30 开始（第 1 天从第一个景点开始，其余天从住宿出发）"
                  if anchor else "每天 09:30 开始")
    itinerary = {
        "generated_at": TODAY,
        "constraints": c,
        "lodging": ({"poi_id": anchor.get("poi_id"), "name": anchor.get("name"),
                     "address": anchor.get("address")} if anchor else None),
        "assumptions": [
            route_note,
            start_note,
            "分天：按经度从西到东排序后按天均分（位置相近的同一天）",
            "交通优先用腾讯路线规划的真实耗时与距离（本地缓存 7 天）；取不到时才用直线估算并标注",
            "停留时长按景点分类默认值",
        ],
        "days": days,
        "totals": totals,
    }
    # 只为已经排好的最终日程取真实折线；缺 key、估算或任一几何失败都会返回
    # unavailable，前端据此保留路线示意。地图补全不能影响排程结果本身。
    itinerary["map"] = build_itinerary_map(
        itinerary,
        points_by_id=all_points,
        matrix=all_matrix,
    )
    if issues:
        return {
            "itinerary": itinerary,
            "stage": "solve",
            "diagnostics": {
                "code": "day_overpacked",
                "message": "；".join(issues),
                "suggestions": ["少选 1 个景点，或换成更顺路的点", "稍后再去，把太远的点放到另一天"],
            },
        }
    return {"itinerary": itinerary, "diagnostics": None, "stage": "solve"}


# ==================== 7. 输出 ====================

def _collect_numbers(obj, out: set | None = None) -> set:
    if out is None:
        out = set()
    if isinstance(obj, bool) or obj is None:
        return out
    if isinstance(obj, (int, float)):
        out.add(str(obj))
        out.add(str(int(obj)))
        out.add(str(round(obj)))
        out.add(str(math.floor(obj)))
        out.add(str(math.ceil(obj)))
    elif isinstance(obj, str):
        out.update(re.findall(r"\d+", obj))
    elif isinstance(obj, dict):
        for v in obj.values():
            _collect_numbers(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _collect_numbers(v, out)
    return out


def _validate_reply(data: dict, c: dict, assumptions: list, payload: dict, budget: dict) -> str:
    assert isinstance(data, dict) and isinstance(data.get("reply"), str), "顶层字段应含 reply"
    reply = (data.get("reply") or "").strip()
    assert 1 <= len(reply) <= 120, f"回复长度不合规({len(reply)}字)"
    assert "\n" not in reply, "回复不应换行"
    for w in BANNED_REPLY:
        assert w not in reply, f"回复出现禁用词「{w}」"
    allowed = _collect_numbers({"c": c, "a": assumptions, "i": payload})
    for num in re.findall(r"\d+", reply):
        assert num in allowed, f"回复出现输入外的数字「{num}」"
    if any(it.get("amount") is None for it in budget["items"]):
        assert any(k in reply for k in ("未核实", "未计入", "没算", "不含", "未包含", "另计")), \
            "门票/住宿未核实时，回复必须说明未计入费用"
    return reply


def _fallback_reply(c: dict, days: list[dict], budget: dict) -> str:
    if days:
        total = budget.get("estimated_total")
        rem = budget.get("remaining_vs_budget")
        n_spots = sum(1 for d in days for it in (d.get("items") or []) if _is_spot_head(it))
        text = f"{c.get('city') or ''}排了 {len(days)} 天共 {n_spots} 个景点，估算花费 {total} 元"
        if isinstance(rem, int):
            text += (f"，按预算 {budget.get('budget_total')} 元还剩 {rem} 元" if rem >= 0
                     else f"，超预算 {abs(rem)} 元")
        text += "；门票和住宿未核实未计入。"
    else:
        text = "这趟暂时没排出合适方案，可以换个条件或稍后再试。"
    return text[:120]


def _build_warnings(kb: dict, budget: dict, days_ww: list[dict]) -> list[str]:
    warnings = list(budget.get("warnings") or [])
    for d in days_ww:
        w = d.get("weather")
        if w and isinstance(w.get("rain_prob"), (int, float)) and w["rain_prob"] >= 50:
            warnings.append(f"{d['date']} 降水概率 {w['rain_prob']}%（{w['text']}），带伞；户外点可备替代安排")
    hol = (kb.get("holiday") or {})
    for h in hol.get("holidays") or []:
        warnings.append(f"行程覆盖 {h['year']} 年 {h['name']}（{h['start_date']}~{h['end_date']}），景区预约和客流可能增加")
    for b in hol.get("school_breaks") or []:
        warnings.append(f"行程落在{b['name']}大致区间（{b['start_md']}~{b['end_md']}），人流和住宿可能更紧张")
    for wd in hol.get("adjust_workdays") or []:
        warnings.append(f"{wd.get('date')} 是{wd.get('reason') or '调休上班日'}，返回上班前的安排请留意")
    warnings.append("实际开放时间和交通安排请以出发前查询为准")
    return warnings


def node_compose(state: TripState) -> dict:
    """查天气、算预算、调 COMPOSE_PROMPT 写最终回复，并整理引用与住宿。"""
    c = state.get("constraints") or {}
    assumptions = list(state.get("assumptions") or [])
    itinerary = state.get("itinerary")
    evidence = state.get("evidence") or []
    kb = state.get("kb") or {}
    days = (itinerary or {}).get("days") or []

    picked_ids = [p.get("poi_id") for p in ((state.get("selected") or {}).get("picks") or [])]
    by_id = {x["poi_id"]: x for x in (state.get("candidates") or []) if x.get("verified")}
    picked = [by_id[i] for i in picked_ids if i in by_id]
    weather = {}
    if picked and c.get("start_date") and days:
        lat = sum(x["lat"] for x in picked) / len(picked)
        lng = sum(x["lng"] for x in picked) / len(picked)
        try:
            weather = fetch_daily_forecast(lat, lng, c["start_date"], len(days))
        except Exception:
            weather = {}

    days_ww = []
    for d in days:
        w = weather.get(d.get("date")) if d.get("date") else None
        dd = dict(d)
        dd["weather"] = ({k: w[k] for k in ("text", "temp_min", "temp_max", "rain_prob", "sunrise", "sunset")}
                         if w else None)
        days_ww.append(dd)

    budget = build_budget({"days": days}, c, state.get("manual_costs"))
    warnings = list(state.get("research_warnings") or []) + _build_warnings(kb, budget, days_ww)
    verified_names = [x.get("name") or "" for x in (state.get("candidates") or []) if x.get("verified")]
    for mg in c.get("must_go") or []:
        if mg and not any(mg in nm or nm in mg for nm in verified_names):
            warnings.append(f"你点名的「{mg}」没有在地图上核实到，暂未排进行程")
    if int(c.get("days") or 1) > 1 and not (itinerary or {}).get("lodging"):
        warnings.append("这次没找到已核实住宿，行程按第一个景点出发、最后一个景点结束来排")
    assumptions.append(f"天气来自 Open-Meteo（查询日 {TODAY}）" if weather else "天气未获取")

    shortfall = int(((state.get("selected") or {}).get("shortfall")) or 0)
    if shortfall:
        target_n = int(((state.get("selected") or {}).get("pick_target")) or 0)
        warnings.insert(0, f"候选景点只有 {target_n} 个可用，比原计划的 {target_n + shortfall} 个少 "
                           f"{shortfall} 个，已按实际数量安排")

    spot_count = sum(1 for d in days_ww for it in (d.get("items") or []) if _is_spot_head(it))
    itinerary_payload = {
        "city": c.get("city"),
        "start_date": c.get("start_date"),
        "days": len(days_ww),
        "spot_count": spot_count,
        "days_detail": [
            {
                "day": d["day"], "date": d["date"], "weather": d.get("weather"),
                "start_anchor": d.get("start_anchor"),
                "end_anchor": d.get("end_anchor"),
                "return_leg": d.get("return_leg"),
                "items": [
                    {"kind": it.get("kind", "spot"), "segment": it.get("segment"),
                     "name": it["name"], "arrive": it["arrive"],
                     "leave": it["leave"], "stay_min": it.get("stay_min"),
                     "travel_mode": it.get("travel_mode"), "travel_min": it.get("travel_min"),
                     "travel_km": it.get("travel_km")}
                    for it in d["items"]
                ],
            }
            for d in days_ww
        ],
        "budget": {
            "budget_total": budget["budget_total"],
            "estimated_total": budget["estimated_total"],
            "remaining_vs_budget": budget["remaining_vs_budget"],
            "over_budget": budget["over_budget"],
            "items": budget["items"],
        },
        "warnings": warnings,
    }

    reply = None
    if days_ww:
        prompt = Template(get_prompt("COMPOSE_PROMPT")).substitute(
            constraints_json=json.dumps(c, ensure_ascii=False),
            assumptions_json=json.dumps(assumptions, ensure_ascii=False),
            itinerary_json=json.dumps(itinerary_payload, ensure_ascii=False),
        )
        for _ in range(2):
            try:
                data = llm.chat_json(prompt, max_tokens=500, temperature=0.2)
                reply = _validate_reply(data, c, assumptions, itinerary_payload, budget)
                break
            except Exception:
                reply = None
    if not reply:
        reply = _fallback_reply(c, days_ww, budget)

    used_ev = []
    for p in ((state.get("selected") or {}).get("picks") or []):
        for ev in p.get("evidence_ids") or []:
            if ev not in used_ev:
                used_ev.append(ev)
    by_ev = {e["ev_id"]: e for e in evidence}
    citations = []
    for ev in used_ev:
        e = by_ev.get(ev)
        if e:
            citations.append({k: e.get(k) for k in
                              ("ev_id", "title", "url", "source_type", "publish_date", "fetched_at", "is_stale")})
    lodgings = [
        {"name": x["name"], "area": x.get("area"),
         "price_range": x.get("price_range") or "未核实",
         "address": x.get("address"), "poi_id": x.get("poi_id"),
         "evidence_ids": x.get("evidence_ids") or [],
         # 保留坐标，结果页编辑（换酒店/重算路线）要靠它当住宿锚点；地图也拿它算首尾
         "lat": x.get("lat"), "lng": x.get("lng"),
         "district": x.get("district"), "category": x.get("category"),
         "verified": True, **({"source": x["source"]} if x.get("source") else {})}
        for x in (state.get("lodgings") or []) if x.get("verified")
    ]
    return {
        "weather": weather,
        "budget": budget,
        "warnings": warnings,
        "assumptions": assumptions,
        "reply": reply,
        "notice": None,
        "citations": citations,
        "lodgings": lodgings,
        "stage": "done",
    }


# ==================== 8. 用户不满意 → 回选点 ====================

CITY_NAMES = (
    "北京", "上海", "广州", "深圳", "杭州", "成都", "重庆", "西安", "南京", "苏州",
    "武汉", "长沙", "厦门", "青岛", "三亚", "昆明", "大理", "丽江", "桂林", "贵阳",
    "张家界", "黄山", "天津", "郑州", "济南", "福州", "泉州", "哈尔滨", "沈阳", "珠海",
)


def _new_city_in_text(text: str, current_city: str | None) -> str | None:
    """反馈里如果出现与当前不同的城市名，视为想换目的地重新开始。"""
    cur = (current_city or "").replace("市", "")
    for c in CITY_NAMES:
        if c in (text or "") and c != cur:
            return c
    return None


def _feedback_mentions(cand: dict, feedback: str, city: str = "") -> bool:
    """反馈里是否点名了这个候选：全名、别名、去城市前缀 / 后缀的简称或复合名分段。"""
    name = str(cand.get("name") or "")
    keys = research.spot_keys(name, cand.get("aliases"), city)
    keys += [p for p in re.split(r"[-－—·()（）/\s]+", name) if len(p) >= 2]
    return any(len(k) >= 2 and k in (feedback or "") for k in keys)


def node_feedback(state: TripState) -> dict:
    """解析用户对结果的不满：点名不要的点、换一批、太赶等反馈。"""
    feedback = sanitize_text(_last_user_text(state))
    new_city = _new_city_in_text(feedback, (state.get("constraints") or {}).get("city"))
    if new_city:
        return {
            "constraints": {},
            "assumptions": [],
            "missing": [],
            "feedback": None,
            "excluded_pois": [],
            "locks": [],
            "manual_costs": {},
            "pick_target_override": None,
            "reselect_count": 0,
            "selected": None,
            "itinerary": None,
            "diagnostics": None,
            "solve_retry_count": 0,
            "clarify_round": 0,
            "notice": None,
            "error": None,
            "stage": "restart",
        }
    if int(state.get("reselect_count") or 0) >= MAX_RESELECTS:
        return {
            "stage": "done",
            "notice": "已经按你的反馈重选过 2 次了，先看看当前这版；想大改可以重新开始。",
        }

    prev_selected = state.get("selected") or {}
    picks = prev_selected.get("picks") or []
    city = (state.get("constraints") or {}).get("city") or ""
    candidates = state.get("candidates") or []
    name_by_id = {x["poi_id"]: x.get("name") or "" for x in candidates}
    cand_by_id = {x["poi_id"]: x for x in candidates if x.get("poi_id")}
    excluded = set(state.get("excluded_pois") or [])     # 保留此前点名排除的点
    locks = [x for x in (state.get("locks") or []) if isinstance(x, dict) and x.get("poi_id")]
    lock_ids = {x["poi_id"] for x in locks}
    # 锁定点后续「点名不要 / 换一批 / 太赶」都保留
    excluded -= lock_ids

    for p in picks:
        pid = p.get("poi_id")
        if pid in lock_ids:
            continue
        cand = cand_by_id.get(pid) or {"name": name_by_id.get(pid, "")}
        if _feedback_mentions(cand, feedback, city):
            excluded.add(pid)
    if any(k in feedback for k in ("换一批", "全部换", "都换", "重新选", "都不满意", "都不喜欢", "换个方案")):
        excluded.update(p["poi_id"] for p in picks
                        if p.get("poi_id") and p.get("poi_id") not in lock_ids)   # 换一批只累加，不清空既往排除

    active_lock_count = sum(
        1 for pid in lock_ids
        if any(x.get("poi_id") == pid and x.get("verified") for x in candidates)
    )
    base_target = prev_selected.get("pick_target") or state.get("pick_target_override")
    target = base_target
    if any(k in feedback for k in ("太赶", "太累", "少一点", "少去", "轻松", "走不动", "别太满")) and base_target:
        target = max(1, int(base_target) - 1)
    if target is not None:
        target = max(int(target), active_lock_count)

    c = dict(state.get("constraints") or {})
    must_go = list(c.get("must_go") or [])
    if must_go:
        kept = []
        for nm in must_go:
            hit = any(nm in name_by_id.get(pid, "") or name_by_id.get(pid, "") in nm for pid in excluded)
            if not hit:
                kept.append(nm)
        c["must_go"] = kept

    return {
        "constraints": c,
        "feedback": feedback,
        "excluded_pois": sorted(excluded),
        "pick_target_override": target,
        "reselect_count": int(state.get("reselect_count") or 0) + 1,
        "selected": None,
        "itinerary": None,
        "diagnostics": None,
        "solve_retry_count": 0,
        "notice": None,
        "error": None,
        "stage": "feedback",
    }


# ==================== 路由 ====================

def route_entry(state: TripState) -> str:
    if state.get("error"):
        return "parse"
    return "feedback" if (state.get("itinerary") or state.get("reply")) else "parse"


def route_after_parse(state: TripState) -> str:
    if state.get("error"):
        return "end"
    if state.get("missing"):
        return "clarify"
    return "kb_match"


def route_after_research(state: TripState) -> str:
    return "end" if state.get("error") else "poi_verify"


def route_after_poi_verify(state: TripState) -> str:
    return "end" if state.get("error") else "select"


def route_after_select(state: TripState) -> str:
    return "end" if state.get("error") else "solve"


def route_after_solve(state: TripState) -> str:
    if not state.get("diagnostics"):
        return "compose"
    if int(state.get("solve_retry_count") or 0) < MAX_SOLVE_RETRIES:
        return "select"
    return "compose"


def route_after_feedback(state: TripState) -> str:
    if state.get("notice") or state.get("error"):
        return "end"
    if state.get("stage") == "restart":
        return "parse"
    return "select"
