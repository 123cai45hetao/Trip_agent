"""检索与核实：拼搜索词（含知识库命中词条/假期）、搜网页存证据、抽候选、腾讯核实。"""
from __future__ import annotations

import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from string import Template

from app.agent import llm
from app.agent.prompts import get_prompt
from app.providers import search_cache
from app.providers.bocha_search import web_search
from app.providers.tencent_map import search_poi

PARTY_HINT = {
    "solo": "一个人", "couple": "情侣", "friends": "朋友",
    "family_kids": "带娃", "family_elders": "带爸妈", "unknown": "",
}
MAX_SEARCH_QUERIES = 7
SEARCH_TOTAL_BUDGET_SEC = 60.0      # 未收录城市最多 7 条查询的总时间预算（单次请求超时在 bocha_search 里降到 12s）
MAX_EVIDENCE = 21
MAX_VERIFY_CANDIDATES = 15
STALE_BEFORE = (date.today() - timedelta(days=365)).isoformat()
FACILITY_WORDS = ("入口", "出口", "停车场", "出入口", "售票", "地铁站", "公交站")
MAX_EXTRACT_ITEMS = 12
KB_PER_SPOT_RESULTS = 2
MAX_KB_EVIDENCE = 30
# P5：网页结果/地点核实短期缓存（同城重复请求不再打外部接口）
BOCHA_CACHE_TTL_SEC = 7 * 86400
BOCHA_EMPTY_TTL_SEC = 3600
POI_CACHE_TTL_SEC = 7 * 86400
POI_EMPTY_TTL_SEC = 86400
DEFAULT_SPOT_SEARCH_WORKERS = 3


def _spot_search_workers() -> int:
    raw = os.environ.get("TRIPICK_SEARCH_WORKERS", "").strip()
    try:
        n = int(raw) if raw else DEFAULT_SPOT_SEARCH_WORKERS
    except ValueError:
        n = DEFAULT_SPOT_SEARCH_WORKERS
    return max(1, min(8, n))


def _web_search_cached(query: str, count: int) -> list[dict]:
    """带短期缓存的网页搜索；异常不缓存（保持原有失败语义）。"""
    key = f"bocha|{count}|{query}"
    if search_cache.enabled():
        hit = search_cache.get(key)
        if hit is not None:
            return list(hit)
    results = web_search(query, count=count)
    if search_cache.enabled():
        ttl = BOCHA_CACHE_TTL_SEC if results else BOCHA_EMPTY_TTL_SEC
        search_cache.set(key, results, ttl)
    return results


def _search_poi_cached(city: str, name: str, limit: int = 5) -> list[dict]:
    """带短期缓存的腾讯地点搜索；异常不缓存（额度/网络错误仍按原样上报）。"""
    key = f"poi|{limit}|{city}|{name}"
    if search_cache.enabled():
        hit = search_cache.get(key)
        if hit is not None:
            return list(hit)
    hits = search_poi(city, name, limit=limit)
    if search_cache.enabled():
        ttl = POI_CACHE_TTL_SEC if hits else POI_EMPTY_TTL_SEC
        search_cache.set(key, hits, ttl)
    return hits
SPOT_NAME_SUFFIXES = (
    "国家湿地公园", "湿地公园", "遗址公园", "风景名胜区", "旅游度假区",
    "景区", "风景区", "公园", "古城",
)

# 明显不是景点/场馆的地点名（餐饮、购物、住宿、特产等），在抽取时兜底过滤
NON_SPOT_NAME_WORDS = (
    "餐厅", "饭店", "自助餐", "小吃", "特产", "腊肠", "茶叶", "茶庄", "火锅", "烧烤",
    "面馆", "米粉", "肠粉", "烧鹅", "酒楼", "酒家", "食府", "美食街", "大排档",
    "酒店", "宾馆", "民宿", "客栈", "青旅", "青年旅舍", "公寓", "旅馆",
    "商场", "购物中心", "百货", "超市", "专卖店", "旗舰店",
)
# 腾讯地点分类里明显属于非游览设施的类目
NON_SPOT_CATEGORY_WORDS = (
    "美食", "餐饮", "购物", "住宿", "生活服务", "公司企业", "金融", "医疗",
    "教育", "政府机构", "机构团体", "公检法", "汽车", "房产", "交通设施", "科研机构",
)


def build_search_queries(c: dict, kb: dict | None = None) -> list[str]:
    """把约束 + 知识库命中词条/假期拼成搜索词（规则模板，不调模型）。

    前 4 条是未收录城市的固定骨架：必去景点、热门景点排名、景点推荐+兴趣、多日行程攻略，
    保证能搜到足够的代表性景点；后 3 条按需补必去、词条、假期。
    """
    city = (c.get("city") or "").strip()
    if not city:
        return []
    queries: list[str] = [
        f"{city} 必去景点 推荐",
        f"{city} 热门景点 排名",
    ]

    kw = " ".join((c.get("interests") or [])[:2])
    queries.append(f"{city} 景点 推荐 {kw}".strip())
    if c.get("days"):
        hint = PARTY_HINT.get(c.get("party") or "", "")
        queries.append(f"{city} {c['days']}天 行程 攻略 {hint}".strip())

    for spot in (c.get("must_go") or [])[:1]:
        queries.append(f"{spot} 开放时间 预约 {city}")

    kb = kb or {}
    for term in (kb.get("matched_terms") or [])[:1]:
        queries.append(f"{city} {term['term']} 推荐")

    holiday = kb.get("holiday") or {}
    hol_names = [h["name"] for h in (holiday.get("holidays") or [])]
    hol_names += [b["name"] for b in (holiday.get("school_breaks") or [])]
    if hol_names:
        queries.append(f"{city} {hol_names[0]} 旅游 预约 人多")

    out, seen = [], set()
    for q in queries:
        q = " ".join(q.split())
        if q and q not in seen:
            seen.add(q)
            out.append(q)
    return out[:MAX_SEARCH_QUERIES]


def build_lodging_queries(c: dict) -> list[str]:
    """住宿搜索词。"""
    city = (c.get("city") or "").strip()
    if not city:
        return []
    budget = c.get("budget_total") or 0
    word = "性价比" if budget and budget <= 3000 else "舒适"
    return [
        f"{city} 酒店 推荐 {word} 地铁沿线",
        f"{city} 民宿 青旅 推荐 住宿",
    ]


def collect_evidence(queries: list[str], count: int = 3, start_at: int = 1,
                     max_items: int = MAX_EVIDENCE, *, budget_sec: float = SEARCH_TOTAL_BUDGET_SEC,
                     clock=time.monotonic, report: dict | None = None) -> list[dict]:
    """逐条调用网页搜索，按链接去重后整理成证据表（ev_0001 起）。

    - 单条查询失败跳过；只要有任意一条成功就继续用已拿到的证据；
    - 总耗时到达 budget_sec 时停止后续查询（避免最坏 7×30s 撞上 240s 前端超时）；
    - 传入 report 时回填 ok_calls / failed_queries / skipped_for_budget / budget_exceeded，
      供上层在结果里写 warning（不再静默降级）；
    - 全部请求失败且一条都没成功时抛 RuntimeError（沿用原行为）。
    """
    queries = [q for q in queries if q]
    if report is not None:
        report.clear()
    if not queries:
        if report is not None:
            report.update({"ok_calls": 0, "failed_queries": 0, "skipped_for_budget": 0,
                           "budget_exceeded": False, "error_samples": []})
        return []
    evidence, seen = [], set()
    today = date.today().isoformat()
    errors: list[str] = []
    ok_calls = 0
    skipped_for_budget = 0
    started = clock()
    for idx, q in enumerate(queries):
        if len(evidence) >= max_items:
            break
        if clock() - started >= budget_sec:
            skipped_for_budget = len(queries) - idx
            break
        try:
            results = _web_search_cached(q, count=count)
        except Exception as e:
            errors.append(str(e))
            continue
        ok_calls += 1
        for r in results:
            if len(evidence) >= max_items:
                break
            url = (r.get("url") or "").strip()
            if not url or url in seen:
                continue
            seen.add(url)
            pub = (r.get("publish_date") or "").strip()
            evidence.append({
                "ev_id": f"ev_{start_at + len(evidence):04d}",
                "title": (r.get("title") or "").strip(),
                "url": url,
                "snippet": (r.get("snippet") or "").strip(),
                "media": (r.get("media") or "").strip(),
                "publish_date": pub,
                "fetched_at": today,
                "source_type": "web",
                "is_stale": (not pub) or (pub < STALE_BEFORE),
            })
    if report is not None:
        report.update({
            "ok_calls": ok_calls,
            "failed_queries": len(errors),
            "skipped_for_budget": skipped_for_budget,
            "budget_exceeded": skipped_for_budget > 0,
            "error_samples": errors[:2],
        })
    if ok_calls == 0 and errors:
        raise RuntimeError(errors[-1])
    return evidence


def _compact(s: str) -> str:
    return re.sub(r"\s+", "", str(s or ""))


def _mentions_any(keys: list[str], text: str) -> bool:
    t = _compact(text)
    return any(k and _compact(k) in t for k in keys)


def spot_keys(name: str, aliases: list[str] | None = None, city: str = "") -> list[str]:
    """景点名的匹配键：全名 + 别名 + 去城市前缀 / 去通用后缀的简称（证据与核实共用）。"""
    name = (name or "").strip()
    if not name:
        return []
    keys = [name, *[str(a).strip() for a in (aliases or []) if str(a).strip()]]
    city = (city or "").strip()
    if city and name.startswith(city) and len(name) - len(city) >= 2:
        keys.append(name[len(city):])
    for suf in SPOT_NAME_SUFFIXES:
        if name.endswith(suf) and len(name) - len(suf) >= 2:
            keys.append(name[:-len(suf)])
            break
    out, seen = [], set()
    for k in keys:
        if k not in seen:
            seen.add(k)
            out.append(k)
    return out


def build_spot_queries(city: str, spots: list[dict]) -> list[str]:
    """已收录城市：按景点名拼补证据的检索词。"""
    out = []
    for s in spots or []:
        name = (s.get("name") or "").strip()
        if name:
            out.append(f"{city} {name}")
    return out


def collect_spot_evidence(city: str, spots: list[dict], *, count: int = KB_PER_SPOT_RESULTS,
                          max_items: int = MAX_KB_EVIDENCE, start_at: int = 1,
                          workers: int | None = None
                          ) -> tuple[list[dict], dict[str, list[str]]]:
    """已收录城市：按景点名搜证据，只留标题/摘要含景点名（或别名）的结果。

    P5：网页搜索小并发（默认 3，受 TRIPICK_SEARCH_WORKERS 控制）并带短期缓存；
    结果仍按景点原顺序整理、按原顺序编号 ev_xxxx，搜索失败语义不变（全失败抛 RuntimeError）。
    返回 (evidence, {景点名: [ev_id, ...]})。
    """
    items = list(spots or [])
    evidence: list[dict] = []
    by_name: dict[str, list[str]] = {}
    seen_urls: set[str] = set()
    errors: list[str] = []
    ok_calls = 0
    today = date.today().isoformat()

    targets = [(i, (s.get("name") or "").strip()) for i, s in enumerate(items)]
    targets = [(i, name) for i, name in targets if name]
    fetched: dict[int, list[dict] | Exception] = {}

    def fetch(index: int, name: str):
        try:
            return index, _web_search_cached(f"{city} {name}", count)
        except Exception as e:  # 单条失败不拖垮整批，按原语义在整理阶段记 errors
            return index, e

    n_workers = _spot_search_workers() if workers is None else max(1, int(workers))
    if n_workers <= 1 or len(targets) <= 1:
        for index, name in targets:
            idx, res = fetch(index, name)
            fetched[idx] = res
    else:
        with ThreadPoolExecutor(max_workers=min(n_workers, len(targets))) as pool:
            futures = [pool.submit(fetch, i, name) for i, name in targets]
            for fut in futures:
                idx, res = fut.result()
                fetched[idx] = res

    for index, spot in enumerate(items):
        name = (spot.get("name") or "").strip()
        if not name:
            continue
        result = fetched.get(index)
        if isinstance(result, Exception):
            errors.append(str(result))
            continue
        ok_calls += 1
        keys = spot_keys(name, spot.get("aliases"), city)
        for r in result or []:
            if len(evidence) >= max_items:
                break
            url = str(r.get("url") or "").strip()
            if not url or url in seen_urls:
                continue
            if not _mentions_any(keys, f"{r.get('title') or ''} {r.get('snippet') or ''}"):
                continue
            seen_urls.add(url)
            pub = str(r.get("publish_date") or "").strip()
            evidence.append({
                "ev_id": f"ev_{start_at + len(evidence):04d}",
                "title": str(r.get("title") or "").strip(),
                "url": url,
                "snippet": str(r.get("snippet") or "").strip(),
                "media": str(r.get("media") or "").strip(),
                "publish_date": pub,
                "fetched_at": today,
                "source_type": "web",
                "is_stale": (not pub) or (pub < STALE_BEFORE),
            })
            by_name.setdefault(name, []).append(evidence[-1]["ev_id"])
    if ok_calls == 0 and errors:
        raise RuntimeError(errors[-1])
    return evidence, by_name


def kb_candidate_items(spots: list[dict], evidence_by_spot: dict[str, list[str]]) -> list[dict]:
    """把有证据的知识库景点转成候选条目（带 tags / activities / best_for）。"""
    items = []
    for spot in spots or []:
        name = (spot.get("name") or "").strip()
        evs = evidence_by_spot.get(name) or []
        if not name or not evs:
            continue
        acts = [str(a).strip() for a in (spot.get("activities") or []) if str(a).strip()]
        summary = "、".join(acts[:2])[:45] or f"{name}是当地可游览的景点"
        items.append({
            "name": name,
            "summary": summary,
            "claim_type": "玩法",
            "evidence_ids": evs[:3],
            "tags": list(spot.get("tags") or []),
            "activities": acts,
            "best_for": list(spot.get("best_for") or []),
            "aliases": list(spot.get("aliases") or []),
        })
    return items


def is_non_spot_name(name: str) -> bool:
    return any(w in (name or "") for w in NON_SPOT_NAME_WORDS)


def clean_candidate_items(raw_items: list[dict], known_ev: set[str]) -> list[dict]:
    """清洗模型抽出的候选：校验证据编号、过滤非景点、同名同类型去重、限量。"""
    merged: dict[tuple[str, str], dict] = {}
    seen_names: list[str] = []
    for it in raw_items or []:
        if not isinstance(it, dict):
            continue
        name = str(it.get("name") or "").strip()
        if not name or is_non_spot_name(name):
            continue
        evs = []
        for ev in it.get("evidence_ids") or []:
            if ev in known_ev and ev not in evs:
                evs.append(ev)
        if not evs:
            continue
        summary = str(it.get("summary") or "").strip()
        if not summary:
            continue
        claim_type = it.get("claim_type") if it.get("claim_type") in ("玩法", "政策") else "玩法"
        key = (name, claim_type)
        if key in merged:
            for ev in evs:
                if ev not in merged[key]["evidence_ids"]:
                    merged[key]["evidence_ids"].append(ev)
            continue
        if name not in seen_names:
            if len(seen_names) >= MAX_EXTRACT_ITEMS:
                continue
            seen_names.append(name)
        merged[key] = {
            "name": name,
            "summary": summary[:45],
            "claim_type": claim_type,
            "evidence_ids": evs,
        }
    return list(merged.values())


def extract_candidates(city: str, evidence: list[dict], knowledge_payload: dict) -> list[dict]:
    """调抽候选提示词：从网页证据里抽景点 + 摘要 + 类型 + 证据编号。"""
    ev_for_prompt = [
        {"ev_id": e["ev_id"], "title": e["title"], "url": e["url"],
         "snippet": e["snippet"][:500], "source_type": e["source_type"],
         "fetched_at": e["fetched_at"]}
        for e in evidence
    ]
    prompt = Template(get_prompt("EXTRACT_CANDIDATES_PROMPT")).substitute(
        city=city,
        evidence_json=json.dumps(ev_for_prompt, ensure_ascii=False),
        knowledge_json=json.dumps(knowledge_payload or {}, ensure_ascii=False),
    )
    last_err: Exception | None = None
    items: list[dict] = []
    for attempt in range(2):
        try:
            data = llm.chat_json(prompt, max_tokens=3000 + attempt * 1000)
            items = clean_candidate_items(data.get("items") or [], {e["ev_id"] for e in evidence})
            if items:
                return items
        except Exception as e:
            last_err = e
    if last_err and not items:
        raise RuntimeError(f"候选抽取失败: {last_err}")
    return items


def extract_lodgings(c: dict, evidence: list[dict], knowledge_payload: dict) -> list[dict]:
    """调抽住宿提示词：从住宿网页证据里抽具体住宿名。"""
    if not evidence:
        return []
    ev_for_prompt = [
        {"ev_id": e["ev_id"], "title": e["title"], "url": e["url"],
         "snippet": e["snippet"][:800], "source_type": e["source_type"],
         "fetched_at": e["fetched_at"]}
        for e in evidence
    ]
    prompt = Template(get_prompt("EXTRACT_LODGINGS_PROMPT")).substitute(
        city=c.get("city") or "",
        constraints_json=json.dumps(c, ensure_ascii=False),
        evidence_json=json.dumps(ev_for_prompt, ensure_ascii=False),
        knowledge_json=json.dumps(knowledge_payload or {}, ensure_ascii=False),
    )
    last_err: Exception | None = None
    data = None
    for attempt in range(2):
        try:
            data = llm.chat_json(prompt, max_tokens=2000 + attempt * 1000)
            break
        except Exception as e:
            last_err = e
    if data is None:
        raise RuntimeError(f"住宿抽取失败: {last_err}")
    known = {e["ev_id"] for e in evidence}
    items, seen = [], set()
    for it in data.get("items") or []:
        if not isinstance(it, dict):
            continue
        name = str(it.get("name") or "").strip()
        if not name or name in seen:
            continue
        evs = []
        for ev in it.get("evidence_ids") or []:
            if ev in known and ev not in evs:
                evs.append(ev)
        if not evs:
            continue
        seen.add(name)
        if len(items) >= 5:
            break
        items.append({
            "name": name,
            "area": (it.get("area") or "").strip(),
            "price_range": (it.get("price_range") or "").strip(),
            "summary": (it.get("summary") or "").strip()[:45],
            "evidence_ids": evs,
        })
    return items


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def _match_score(poi: dict, key: str) -> int:
    """候选匹配打分：同名或包含加分，景点分类加分，出入口/停车场减分；≤0 视为未匹配。"""
    n = _norm(poi.get("name") or "")
    if not key or not n:
        return -1
    if n == key:
        score = 6
    elif key in n or n in key:
        score = 2
    else:
        return -1
    category = poi.get("category") or ""
    if any(w in category for w in NON_SPOT_CATEGORY_WORDS):
        return -1
    if "旅游景点" in category:
        score += 4
    if any(w in n for w in FACILITY_WORDS):
        score -= 5
    return score


def _lodging_score(poi: dict, key: str) -> int:
    n = _norm(poi.get("name") or "")
    if not key or not n:
        return -1
    if n == key:
        score = 6
    elif key in n or n in key:
        score = 2
    else:
        return -1
    cat = poi.get("category") or ""
    if any(w in cat for w in ("住宿", "酒店", "宾馆", "民宿", "旅馆", "公寓")):
        score += 4
    else:
        score -= 3
    if any(w in n for w in ("停车场", "入口", "出口", "售票")):
        score -= 5
    return score


_VERIFY_ERROR_KINDS = ("quota", "rate_limit", "config", "network", "http", "api")


def _verify_report_init(report: dict | None) -> None:
    """核实报告：ok_calls / failed_calls / kinds / error_samples（用于区分额度与连不上）。"""
    if report is not None:
        report.clear()
        report.update({"ok_calls": 0, "failed_calls": 0, "kinds": [], "error_samples": []})


def _verify_ok(report: dict | None) -> None:
    if report is not None:
        report["ok_calls"] += 1


def _verify_note(report: dict | None, exc: Exception) -> None:
    if report is None:
        return
    kind = getattr(exc, "kind", "")
    if kind not in _VERIFY_ERROR_KINDS:
        msg = str(exc)
        low = msg.lower()
        if "status=121" in msg or "每日调用量" in msg or "额度" in msg or "quota" in low:
            kind = "quota"
        elif "status=120" in msg or "频繁" in msg or "频率" in msg or "rate limit" in low or "429" in msg:
            kind = "rate_limit"
        elif ("TENCENT_MAP_KEY" in msg or "status=311" in msg or "未授权" in msg
              or "格式错误" in msg):
            kind = "config"
        elif "请求失败" in msg or "HTTP" in msg or "timeout" in low or "timed out" in low:
            kind = "network"
        else:
            kind = "api"
    report["failed_calls"] += 1
    report["kinds"].append(kind)
    if len(report["error_samples"]) < 2:
        report["error_samples"].append(str(exc)[:160])


def verify_failure_kind(report: dict | None) -> str | None:
    """核实失败的类型（按用户可理解程度排优先级）：quota > rate_limit > unavailable。"""
    if not report:
        return None
    kinds = report.get("kinds") or []
    if "quota" in kinds:
        return "quota"
    if "rate_limit" in kinds:
        return "rate_limit"
    return "unavailable" if kinds else None


def verify_with_tencent(city: str, items: list[dict], max_names: int = MAX_VERIFY_CANDIDATES,
                        *, report: dict | None = None) -> list[dict]:
    """按名称调腾讯地点搜索核实是否存在，取坐标/地址/分类。

    传 report 时回填 ok_calls / failed_calls / kinds / error_samples，
    供节点区分“腾讯额度用完 / 连不上”与“确实匹配不到”，不再把接口异常静默当成没核实到。
    """
    _verify_report_init(report)
    grouped: dict[str, dict] = {}
    for it in items:
        name = (it.get("name") or "").strip()
        if not name:
            continue
        g = grouped.setdefault(name, {"claims": [], "evidence_ids": [], "extra": {}})
        g["claims"].append({
            "summary": it.get("summary") or "",
            "claim_type": it.get("claim_type") or "玩法",
            "evidence_ids": list(it.get("evidence_ids") or []),
        })
        for ev in it.get("evidence_ids") or []:
            if ev not in g["evidence_ids"]:
                g["evidence_ids"].append(ev)
        for k in ("tags", "activities", "best_for", "aliases"):
            if it.get(k) and k not in g["extra"]:
                g["extra"][k] = list(it.get(k))

    candidates = []
    for name, g in list(grouped.items())[:max_names]:
        base = {"name": name, "claims": g["claims"], "evidence_ids": g["evidence_ids"],
                **g.get("extra", {})}
        try:
            hits = _search_poi_cached(city, name, limit=5)
            _verify_ok(report)
        except Exception as e:
            _verify_note(report, e)
            hits = []
        keys = [_norm(k) for k in spot_keys(name, g.get("extra", {}).get("aliases"), city)]
        scored = [(max(_match_score(h, k) for k in keys), h) for h in hits]
        scored = [(sc, h) for sc, h in scored if sc > 0]
        match = max(scored, key=lambda x: x[0])[1] if scored else None
        if match:
            aliases = list(base.get("aliases") or [])
            if match["name"] != name and name not in aliases:
                aliases.append(name)          # 官方名替换后保留候选原名，便于反馈点名与简称匹配
            base.update({
                "poi_id": match["poi_id"], "name": match["name"],
                "address": match["address"], "category": match["category"],
                "district": match["district"], "lng": match["lng"],
                "lat": match["lat"], "verified": True,
            })
            if aliases:
                base["aliases"] = aliases
        else:
            base.update({"poi_id": None, "verified": False})
        candidates.append(base)
    return candidates


def verify_lodgings(city: str, items: list[dict], max_names: int = 5,
                    *, report: dict | None = None) -> list[dict]:
    """核实住宿名称是否真实存在；report 口径同 verify_with_tencent。"""
    _verify_report_init(report)
    generic_words = ("附近", "周边", "连锁酒店", "商务连锁", "房源", "区酒店", "酒店推荐")
    grouped: dict[str, dict] = {}
    for it in items:
        name = (it.get("name") or "").strip()
        if not name or name in ("酒店", "民宿", "公寓", "青旅", "旅馆"):
            continue
        if any(w in name for w in generic_words):
            continue
        g = grouped.setdefault(name, {"area": "", "price_range": "", "claims": [], "evidence_ids": []})
        if not g["area"] and it.get("area"):
            g["area"] = it["area"]
        if not g["price_range"] and it.get("price_range"):
            g["price_range"] = it["price_range"]
        claim = {"summary": it.get("summary") or "", "evidence_ids": list(it.get("evidence_ids") or [])}
        if claim not in g["claims"]:
            g["claims"].append(claim)
        for ev in it.get("evidence_ids") or []:
            if ev not in g["evidence_ids"]:
                g["evidence_ids"].append(ev)

    results = []
    for name, g in list(grouped.items())[:max_names]:
        base = {"name": name, "area": g["area"], "price_range": g["price_range"],
                "claims": g["claims"], "evidence_ids": g["evidence_ids"]}
        try:
            hits = _search_poi_cached(city, name, limit=5)
            _verify_ok(report)
        except Exception as e:
            _verify_note(report, e)
            hits = []
        key = _norm(name)
        scored = [(_lodging_score(h, key), h) for h in hits]
        scored = [(sc, h) for sc, h in scored if sc > 0]
        match = max(scored, key=lambda x: x[0])[1] if scored else None
        if match:
            aliases = list(base.get("aliases") or [])
            if match["name"] != name and name not in aliases:
                aliases.append(name)          # 官方名替换后保留候选原名，便于反馈点名与简称匹配
            base.update({
                "poi_id": match["poi_id"], "name": match["name"],
                "address": match["address"], "category": match["category"],
                "district": match["district"], "lng": match["lng"],
                "lat": match["lat"], "verified": True,
            })
            if aliases:
                base["aliases"] = aliases
        else:
            base.update({"poi_id": None, "verified": False})
        results.append(base)
    return results
