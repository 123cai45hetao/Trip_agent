"""LangGraph 流程的共享状态定义（短期记忆，仅当前页面会话使用）。"""
from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict


class TripState(TypedDict, total=False):
    # 当前会话对话（只存本次请求；退出页面/刷新即清空）
    messages: Annotated[list[dict], operator.add]
    stage: str

    # 约束抽取
    constraints: dict
    missing: list[str]
    assumptions: list[str]
    clarify_round: int
    city_guess: str | None          # 疑似写错城市时给用户的确认建议（#4）
    city_suspect: str | None        # 被怀疑写错的原词（用户坚持原词时用于放行）

    # 知识库匹配
    kb: dict

    # 检索与核实
    search_queries: list[str]
    evidence: list[dict]
    raw_candidates: list[dict]
    raw_lodgings: list[dict]
    candidates: list[dict]       # 已核实候选（verified 标记）
    lodgings: list[dict]

    # 选点与排程
    selected: dict | None
    itinerary: dict | None
    diagnostics: dict | None
    solve_retry_count: int

    # 用户不满意重选
    feedback: str | None
    excluded_pois: list[str]
    pick_target_override: int | None
    reselect_count: int

    # P6 清单式编辑
    locks: list[dict]          # [{poi_id, name, day}] 锁在行程里当前那一天
    manual_costs: dict         # {"tickets": {poi_id: 元}, "lodging": 元}（用户手填，全部为正整数）

    # 输出
    research_warnings: list[str]
    weather: dict | None
    budget: dict | None
    warnings: list[str]
    reply: str | None
    notice: str | None
    citations: list[dict]
    error: str | None
