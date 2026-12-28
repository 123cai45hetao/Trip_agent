"""选点：候选池整理、拼 SELECT_PROMPT、校验模型返回。"""
from __future__ import annotations

import json
import re
from string import Template

from app.agent import llm
from app.agent.prompts import get_prompt

BANNED = ["节点", "检索", "证据", "模型", "AI", "接口", "数据库", "session",
          "已识别", "未识别", "匹配到", "你选择了", "你认可了", "按你的意思",
          "亲", "宝子", "绝绝子", "天花板", "```"]


def per_day(party: str | None) -> int:
    """每天选几个点：一个人 4 个，带娃 / 带爸妈 2 个，其余 3 个。"""
    if party == "solo":
        return 4
    return 2 if party in ("family_kids", "family_elders") else 3


def build_pool(candidates: list[dict], excluded_pois: list[str] | None = None) -> list[dict]:
    """从已核实候选里生成选点候选池（排除用户明确不要的点）。"""
    excluded = set(excluded_pois or [])
    pool = []
    for x in candidates or []:
        if not x.get("verified"):
            continue
        if x.get("poi_id") in excluded:
            continue
        pool.append({
            "poi_id": x["poi_id"],
            "name": x["name"],
            "category": x.get("category"),
            "tags": list(x.get("tags") or []),
            "activities": list(x.get("activities") or []),
            "best_for": list(x.get("best_for") or []),
            "evidence_ids": list(x.get("evidence_ids") or []),
        })
    return pool


def evidence_for_pool(pool: list[dict], evidence: list[dict]) -> list[dict]:
    """挑出候选池引用到的证据摘要（截 400 字）。"""
    used = {ev for p in pool for ev in (p.get("evidence_ids") or [])}
    out = []
    known = {e["ev_id"] for e in evidence or []}
    missing = used - known
    assert not missing, f"候选引用了不存在的证据: {sorted(missing)}"
    for e in evidence or []:
        if e["ev_id"] in used:
            out.append({
                "ev_id": e["ev_id"],
                "title": e["title"],
                "url": e["url"],
                "snippet": (e.get("snippet") or "")[:400],
                "source_type": e.get("source_type", "web"),
                "is_stale": bool(e.get("is_stale", False)),
            })
    return out


def build_prompt(*, constraints: dict, assumptions: list, pool: list[dict], evidence: list[dict],
                 diagnostics: dict | None, target: int, feedback: str | None,
                 locks: list[dict] | None = None) -> str:
    """渲染 SELECT_PROMPT（首次 feedback 传 null）。locks 为必须保留的锁定点。"""
    return Template(get_prompt("SELECT_PROMPT")).substitute(
        constraints_json=json.dumps(constraints, ensure_ascii=False),
        assumptions_json=json.dumps(assumptions or [], ensure_ascii=False),
        candidates_json=json.dumps(pool, ensure_ascii=False),
        evidence_json=json.dumps(evidence, ensure_ascii=False),
        diagnostics_json=json.dumps(diagnostics, ensure_ascii=False) if diagnostics else "null",
        pick_target=str(target),
        feedback_json=json.dumps(feedback, ensure_ascii=False) if feedback else "null",
        locks_json=json.dumps(locks or [], ensure_ascii=False),
    )


def normalize_selection(data: dict, pool: list[dict]) -> dict:
    """整理模型返回：去掉多余字段，补齐/清洗 evidence_ids，缺 summary 给默认句。"""
    if not isinstance(data, dict):
        return data
    pool_by_id = {p["poi_id"]: p for p in pool}
    picks = data.get("picks")
    if isinstance(picks, list):
        clean = []
        for p in picks:
            if not isinstance(p, dict):
                continue
            pid = p.get("poi_id")
            cand = pool_by_id.get(pid)
            evs = [e for e in (p.get("evidence_ids") or []) if isinstance(e, str)]
            if cand:
                allowed = set(cand.get("evidence_ids") or [])
                evs = [e for e in evs if e in allowed]
                if not evs:
                    evs = list(cand.get("evidence_ids") or [])[:2]
            clean.append({
                "poi_id": pid,
                "reason": str(p.get("reason") or "").strip(),
                "evidence_ids": evs,
            })
        data = dict(data)
        data["picks"] = clean
    summary = str(data.get("summary") or "").strip()
    if not summary:
        data = dict(data)
        data["summary"] = "按你的条件挑出顺路的几个点。"
    return data


def validate_selection(data: dict, pool: list[dict], evidence: list[dict],
                       constraints: dict, target: int,
                       required_ids: list[str] | None = None) -> None:
    """校验选点返回：数量、候选池、必去点、锁定点、证据编号、理由长度/禁词/数字来源。"""
    assert isinstance(data, dict) and isinstance(data.get("picks"), list), "顶层应含 picks 数组"
    picks = data["picks"]
    assert len(picks) == target, f"选了 {len(picks)} 个，期望 {target} 个"

    pool_by_id = {p["poi_id"]: p for p in pool}
    ids = [p.get("poi_id") for p in picks]
    assert len(ids) == len(set(ids)), "poi_id 有重复"
    assert set(ids) <= set(pool_by_id), "选了候选池外的地点"

    must_go = constraints.get("must_go") or []
    for spot in must_go:
        for p in pool:
            if spot and (spot in p["name"] or p["name"] in spot):
                assert p["poi_id"] in ids, f"必去点「{spot}」没有被选中"

    for pid in required_ids or []:
        if pid in pool_by_id:
            assert pid in ids, f"锁定的地点「{pool_by_id[pid].get('name') or pid}」必须保留"

    all_text = json.dumps({"pool": pool, "evidence": evidence, "constraints": constraints},
                          ensure_ascii=False)
    allowed_nums = set(re.findall(r"\d+", all_text))

    for p in picks:
        assert set(p) == {"poi_id", "reason", "evidence_ids"}, f"pick 字段不对: {list(p)}"
        reason = (p.get("reason") or "").strip()
        assert 5 <= len(reason) <= 80, f"理由长度不合规({len(reason)}字): {reason}"
        for w in BANNED:
            assert w not in reason, f"理由出现禁用词「{w}」: {reason}"
        evs = p.get("evidence_ids") or []
        assert evs, "理由缺 evidence_ids"
        allowed_ev = set(pool_by_id[p["poi_id"]]["evidence_ids"])
        assert set(evs) <= allowed_ev, f"{p['poi_id']} 引用了不属于它的证据 {set(evs) - allowed_ev}"
        for num in re.findall(r"\d+", reason):
            assert num in allowed_nums, f"理由出现输入外的数字「{num}」: {reason}"

    summary = (data.get("summary") or "").strip()
    assert 1 <= len(summary) <= 50, f"summary 长度不合规: {len(summary)}"
    for w in BANNED:
        assert w not in summary, f"summary 出现禁用词「{w}」"


def fallback_selection(pool: list[dict], candidates: list[dict], constraints: dict,
                       target: int, required_ids: list[str] | None = None) -> dict | None:
    """模型选点连续失败时的兜底：锁定点 + 必去点优先，按候选顺序取满目标数，理由用候选已有摘要。"""
    if not pool:
        return None
    by_id = {c["poi_id"]: c for c in candidates if c.get("poi_id")}
    must_go = constraints.get("must_go") or []
    required = [pid for pid in (required_ids or []) if any(p["poi_id"] == pid for p in pool)]

    def is_must(name: str) -> bool:
        return any(m and (m in name or name in m) for m in must_go)

    locked_first = [p for pid in required for p in pool if p["poi_id"] == pid]
    rest = [p for p in pool if p["poi_id"] not in required]
    ordered = locked_first + [p for p in rest if is_must(p["name"])] + [p for p in rest if not is_must(p["name"])]
    picks = []
    for p in ordered[:max(1, target)]:
        claims = (by_id.get(p["poi_id"]) or {}).get("claims") or []
        summary = ""
        for cl in claims:
            if cl.get("claim_type") == "玩法" and cl.get("summary"):
                summary = str(cl["summary"]).strip()
                break
        if not summary and claims:
            summary = str(claims[0].get("summary") or "").strip()
        reason = summary[:40] if len(summary) >= 5 else "顺路可逛，适合安排进当天行程"
        picks.append({
            "poi_id": p["poi_id"],
            "reason": reason,
            "evidence_ids": list(p.get("evidence_ids") or [])[:2],
        })
    return {"picks": picks, "summary": "按候选顺序先排了一版。"} if picks else None


def request_selection(prompt: str, pool: list[dict], evidence: list[dict],
                      constraints: dict, target: int, attempts: int = 2,
                      required_ids: list[str] | None = None) -> dict:
    """调模型选点，校验失败最多重试 1 次；重试时把上次未通过的原因告诉模型。"""
    last_err: Exception | None = None
    prompt_try = prompt
    for _ in range(max(1, attempts)):
        try:
            data = llm.chat_json(prompt_try, max_tokens=1800)
            data = normalize_selection(data, pool)
            validate_selection(data, pool, evidence, constraints, target,
                               required_ids=required_ids)
            return data
        except Exception as e:
            last_err = e
            prompt_try = prompt + f"\n\n（上一次输出未通过校验：{str(e)[:80]}。请严格按输出格式重新输出纯 JSON。）"
    raise RuntimeError(f"选点未通过校验: {last_err}")
