"""第二步：搜索景点与住宿 → 抽取候选 → 用腾讯地点搜索核实。

结果保存到 data/dev/research_result.json，供后续选点步骤使用。
"""
import json
import os
import re
import sys
from datetime import date, timedelta
from pathlib import Path
from string import Template

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
from openai import OpenAI

from app.providers.bocha_search import web_search
from app.providers.tencent_map import search_poi

load_dotenv(ROOT / ".env")

# 提示词统一维护在 docs/prompts.md，启动时读取
_md = (ROOT / "docs" / "prompts.md").read_text(encoding="utf-8")
_m = re.search(r"## 2\. `EXTRACT_CANDIDATES_PROMPT`.*?```text\n(.*?)\n```", _md, re.S)
assert _m, "docs/prompts.md 中缺少 EXTRACT_CANDIDATES_PROMPT"
EXTRACT_PROMPT = _m.group(1)

_m2 = re.search(r"## 2b\. `EXTRACT_LODGINGS_PROMPT`.*?```text\n(.*?)\n```", _md, re.S)
assert _m2, "docs/prompts.md 中缺少 EXTRACT_LODGINGS_PROMPT"
EXTRACT_LODGING_PROMPT = _m2.group(1)

TODAY = date.today().isoformat()
STALE_BEFORE = (date.today() - timedelta(days=365)).isoformat()   # 早于一年前视为旧文

# 样例约束条件：深圳 2 天、预算 2000、一个人
DEMO_CONSTRAINTS = {
    "city": "深圳", "days": 2, "start_date": "2026-12-19",
    "budget_total": 2000, "party": "solo", "pace": "normal",
    "interests": [], "must_go": [],
}

PARTY_HINT = {
    "solo": "一个人", "couple": "情侣", "friends": "朋友",
    "family_kids": "带娃", "family_elders": "带爸妈", "unknown": "",
}

client = OpenAI(
    api_key=os.environ["ZHIPU_API_KEY"],
    base_url=os.environ.get("ZHIPU_BASE_URL", "https://open.bigmodel.cn/api/paas/v4/"),
)


def load_llm_json(raw: str) -> dict:
    """解析模型返回的 JSON，允许外层 ```json 代码块与末尾引号残渣。"""
    t = raw.strip()
    if t.startswith("```"):
        first_nl = t.find("\n")
        t = t[first_nl + 1:].strip() if first_nl != -1 else ""
    obj, end = json.JSONDecoder().raw_decode(t)
    rest = t[end:].strip()
    if rest.strip("`\"' \r\n"):
        raise ValueError(f"JSON 后有多余内容: {rest[:60]!r}")
    return obj


def build_search_queries(c: dict) -> list[str]:
    """把约束拼成检索词：固定骨架（必去 / 热门排名 / 景点推荐 / 多日攻略）+ 必去。"""
    city = (c.get("city") or "").strip()
    if not city:
        return []
    queries = [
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

    out, seen = [], set()
    for q in queries:
        q = " ".join(q.split())
        if q and q not in seen:
            seen.add(q)
            out.append(q)
    return out[:7]


def collect_evidence(queries: list[str], count: int = 4, start_at: int = 1) -> list[dict]:
    """逐条搜索，按链接去重后整理为证据表，编号从 start_at 起。"""
    evidence, seen_urls = [], set()
    for q in queries:
        try:
            results = web_search(q, count=count)
        except Exception as e:
            print(f"[警告] 搜索失败（{q}）：{e}")
            continue
        for r in results:
            url = r["url"]
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            pub = r["publish_date"]
            evidence.append({
                "ev_id": f"ev_{start_at + len(evidence):04d}",
                "title": r["title"],
                "url": url,
                "snippet": r["snippet"],
                "media": r["media"],
                "publish_date": pub,
                "fetched_at": TODAY,
                "source_type": "web",
                "is_stale": (not pub) or (pub < STALE_BEFORE),
            })
    return evidence


def extract_candidates(city: str, evidence: list[dict]) -> list[dict]:
    """从证据摘要中抽取景点名称、玩法摘要、类型与证据编号。"""
    evidence_for_prompt = [
        {k: e[k] for k in ("ev_id", "title", "url", "snippet", "source_type", "fetched_at")}
        for e in evidence
    ]
    prompt = Template(EXTRACT_PROMPT).substitute(
        city=city,
        evidence_json=json.dumps(evidence_for_prompt, ensure_ascii=False),
        knowledge_json="{}",
    )
    resp = client.chat.completions.create(
        model=os.environ["ZHIPU_MODEL"],
        messages=[{"role": "user", "content": prompt}],
        temperature=0.1,
        max_tokens=3000,
    )
    raw = (resp.choices[0].message.content or "").strip()
    if resp.choices[0].finish_reason == "length":
        print("[警告] 模型输出被 max_tokens 截断，JSON 可能不完整")
    try:
        data = load_llm_json(raw)
    except Exception:
        print("[解析失败] 抽取候选原始返回：\n" + raw)
        raise
    return data.get("items") or []


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


FACILITY_WORDS = ("入口", "出口", "停车场", "出入口", "售票", "地铁站", "公交站")


def _match_score(poi: dict, key: str) -> int:
    """候选匹配打分：同名或包含加分，景点分类加分，出入口 / 停车场等减分；≤0 视为未匹配。"""
    n = _norm(poi.get("name") or "")
    if not key or not n:
        return -1
    if n == key:
        score = 6
    elif key in n or n in key:
        score = 2
    else:
        return -1
    if "旅游景点" in (poi.get("category") or ""):
        score += 4
    if any(w in n for w in FACILITY_WORDS):
        score -= 5
    return score


def verify_with_tencent(city: str, items: list[dict], max_names: int = 6) -> list[dict]:
    """按抽取出的名称调用腾讯地点搜索核实名称、地址与坐标。"""
    grouped: dict[str, dict] = {}
    for it in items:
        name = (it.get("name") or "").strip()
        if not name:
            continue
        g = grouped.setdefault(name, {"claims": [], "evidence_ids": []})
        g["claims"].append({
            "summary": (it.get("summary") or "").strip(),
            "claim_type": it.get("claim_type") or "玩法",
            "evidence_ids": list(it.get("evidence_ids") or []),
        })
        for ev in it.get("evidence_ids") or []:
            if ev not in g["evidence_ids"]:
                g["evidence_ids"].append(ev)

    candidates = []
    for name, g in list(grouped.items())[:max_names]:
        base = {"name": name, "claims": g["claims"], "evidence_ids": g["evidence_ids"]}
        try:
            hits = search_poi(city, name, limit=5)
        except Exception as e:
            print(f"[警告] 腾讯核实失败（{name}）：{e}")
            hits = []
        key = _norm(name)
        scored = [(_match_score(h, key), h) for h in hits]
        scored = [(sc, h) for sc, h in scored if sc > 0]
        match = max(scored, key=lambda x: x[0])[1] if scored else None
        if match:
            base.update({
                "poi_id": match["poi_id"],
                "name": match["name"],
                "address": match["address"],
                "category": match["category"],
                "district": match["district"],
                "lng": match["lng"],
                "lat": match["lat"],
                "verified": True,
            })
        else:
            base.update({"poi_id": None, "verified": False})
        candidates.append(base)
    return candidates


def build_lodging_queries(c: dict) -> list[str]:
    """拼住宿搜索词。"""
    city = (c.get("city") or "").strip()
    if not city:
        return []
    budget = c.get("budget_total") or 0
    word = "性价比" if budget and budget <= 3000 else "舒适"
    queries = [
        f"{city} 酒店 推荐 {word} 地铁沿线",
        f"{city} 民宿 青旅 推荐 住宿",
    ]
    out, seen = [], set()
    for q in queries:
        q = " ".join(q.split())
        if q and q not in seen:
            seen.add(q)
            out.append(q)
    return out


def extract_lodgings(city: str, constraints: dict, evidence: list[dict]) -> list[dict]:
    """从住宿证据中抽取具体酒店 / 民宿名称、区域、参考价与摘要。"""
    evidence_for_prompt = [
        {**{k: e[k] for k in ("ev_id", "title", "url", "source_type", "fetched_at")},
         "snippet": e["snippet"][:800]}
        for e in evidence
    ]
    prompt = Template(EXTRACT_LODGING_PROMPT).substitute(
        city=city,
        constraints_json=json.dumps(constraints, ensure_ascii=False),
        evidence_json=json.dumps(evidence_for_prompt, ensure_ascii=False),
        knowledge_json="{}",
    )
    resp = client.chat.completions.create(
        model=os.environ["ZHIPU_MODEL"],
        messages=[{"role": "user", "content": prompt}],
        temperature=0.1,
        max_tokens=2000,
    )
    raw = (resp.choices[0].message.content or "").strip()
    if resp.choices[0].finish_reason == "length":
        print("[警告] 住宿抽取被 max_tokens 截断，JSON 可能不完整")
    try:
        data = load_llm_json(raw)
    except Exception:
        print("[解析失败] 抽取住宿原始返回：\n" + raw)
        raise
    return data.get("items") or []


def _lodging_score(poi: dict, key: str) -> int:
    """住宿匹配打分：同名或包含加分，住宿类分类加分，停车场 / 入口等减分。"""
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


def verify_lodgings(city: str, items: list[dict], max_names: int = 5) -> list[dict]:
    """按抽取出的住宿名称调用腾讯地点搜索核实名称、地址与坐标。"""
    generic_words = ("附近", "周边", "连锁酒店", "商务连锁", "房源", "区酒店", "酒店推荐")
    grouped: dict[str, dict] = {}
    for it in items:
        name = (it.get("name") or "").strip()
        if not name or name in ("酒店", "民宿", "公寓", "青旅", "旅馆"):
            continue
        if any(w in name for w in generic_words):
            print(f"[丢弃] 非具体店名：{name}")
            continue
        g = grouped.setdefault(name, {"area": "", "price_range": "", "claims": [], "evidence_ids": []})
        if not g["area"] and it.get("area"):
            g["area"] = it["area"]
        if not g["price_range"] and it.get("price_range"):
            g["price_range"] = it["price_range"]
        claim = {
            "summary": (it.get("summary") or "").strip(),
            "evidence_ids": list(it.get("evidence_ids") or []),
        }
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
            hits = search_poi(city, name, limit=5)
        except Exception as e:
            print(f"[警告] 腾讯核实住宿失败（{name}）：{e}")
            hits = []
        key = _norm(name)
        scored = [(_lodging_score(h, key), h) for h in hits]
        scored = [(sc, h) for sc, h in scored if sc > 0]
        match = max(scored, key=lambda x: x[0])[1] if scored else None
        if match:
            base.update({
                "poi_id": match["poi_id"], "name": match["name"], "address": match["address"],
                "category": match["category"], "district": match["district"],
                "lng": match["lng"], "lat": match["lat"], "verified": True,
            })
        else:
            base.update({"poi_id": None, "verified": False})
        results.append(base)
    return results


def main() -> None:
    c = DEMO_CONSTRAINTS
    print("条件：", json.dumps(c, ensure_ascii=False))

    queries = build_search_queries(c)
    print("\n[搜索词]")
    for q in queries:
        print("  -", q)

    evidence = collect_evidence(queries, count=4)
    with_link = sum(1 for e in evidence if e["url"])
    print(f"\n[证据] 共 {len(evidence)} 条，有链接 {with_link} 条")
    for e in evidence:
        print(f"  {e['ev_id']} | {e['publish_date'] or '无日期'} | {e['media'] or '无来源'} | {e['title'][:36]}")

    if not evidence:
        print("没有证据，结束。")
        return

    items = extract_candidates(c["city"], evidence)
    print(f"\n[抽取] 模型从证据中抽出 {len(items)} 条")
    for it in items[:12]:
        print(f"  - {it.get('name')} | {it.get('claim_type')} | 证据 {','.join(it.get('evidence_ids') or [])} | {str(it.get('summary') or '')[:40]}")

    candidates = verify_with_tencent(c["city"], items, max_names=8)
    print(f"\n[核实后的候选景点] 共 {len(candidates)} 个")
    for cand in candidates:
        if cand["verified"]:
            print(f"  [已核实] {cand['name']} | {cand['category']} | 坐标({cand['lng']},{cand['lat']}) | {cand['address']}")
        else:
            print(f"  [未核实] {cand['name']}（腾讯地点搜索未匹配到）")
        print(f"          证据 {','.join(cand['evidence_ids'])} | 摘要 {len(cand['claims'])} 条")
        for cl in cand["claims"][:2]:
            print(f"          [{cl['claim_type']}] {cl['summary'][:48]} ({','.join(cl['evidence_ids'])})")

    # 住宿：搜索 -> 抽候选 -> 腾讯核实
    print("\n========== 住宿 ==========")
    lq = build_lodging_queries(c)
    print("[住宿搜索词]")
    for q in lq:
        print("  -", q)

    lodging_evidence = collect_evidence(lq, count=3, start_at=len(evidence) + 1)
    print(f"\n[住宿证据] 共 {len(lodging_evidence)} 条，有链接 {sum(1 for e in lodging_evidence if e['url'])} 条")
    for e in lodging_evidence:
        print(f"  {e['ev_id']} | {e['publish_date'] or '无日期'} | {e['media'] or '无来源'} | {e['title'][:36]}")

    lodgings = []
    if lodging_evidence:
        lodging_items = extract_lodgings(c["city"], c, lodging_evidence)
        print(f"\n[抽取住宿] {len(lodging_items)} 条")
        for it in lodging_items[:4]:
            print(f"  - {it.get('name')} | {it.get('area')} | 参考价:{it.get('price_range') or '未核实'} | 证据 {','.join(it.get('evidence_ids') or [])} | {str(it.get('summary') or '')[:36]}")

        lodgings = verify_lodgings(c["city"], lodging_items, max_names=5)
        print(f"\n[核实后的住宿候选] 共 {len(lodgings)} 个")
        for lg in lodgings:
            if lg["verified"]:
                print(f"  [已核实] {lg['name']} | {lg['category']} | 参考价:{lg['price_range'] or '未核实'} | {lg['address']}")
            else:
                print(f"  [未核实] {lg['name']}（腾讯地点搜索未匹配到） | 参考价:{lg['price_range'] or '未核实'}")
            print(f"          证据 {','.join(lg['evidence_ids'])} | 摘要 {len(lg['claims'])} 条")
            for cl in lg["claims"][:2]:
                print(f"          {cl['summary'][:48]} ({','.join(cl['evidence_ids'])})")

    # 保存结果供选点步骤读取
    result = {
        "generated_at": TODAY,
        "constraints": c,
        "assumptions": [],
        "evidence": evidence + lodging_evidence,
        "candidates": candidates,
        "lodgings": lodgings,
    }
    out_dir = ROOT / "data" / "dev"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "research_result.json"
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    stale_n = sum(1 for e in result["evidence"] if e.get("is_stale"))
    print(f"\n[已保存] {out_path.relative_to(ROOT)}：证据 {len(result['evidence'])} 条（旧文 {stale_n} 条），"
          f"景点候选 {len(candidates)} 个（已核实 {sum(1 for x in candidates if x['verified'])}），"
          f"住宿候选 {len(lodgings)} 个（已核实 {sum(1 for x in lodgings if x['verified'])}）")


if __name__ == "__main__":
    main()
