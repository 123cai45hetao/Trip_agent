"""第五步：查询天气、汇总预算并生成最终回复。

读取 route_result / select_result / research_result，结果保存到 data/dev/itinerary_result.json。
"""
import json
import math
import os
import re
import sys
from datetime import date
from pathlib import Path
from string import Template

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
from openai import OpenAI

from app.providers.weather import fetch_daily_forecast
from app.services.budget import build_budget

load_dotenv(ROOT / ".env")

_md = (ROOT / "docs" / "prompts.md").read_text(encoding="utf-8")
_m = re.search(r"## 4\. `COMPOSE_PROMPT`.*?```text\n(.*?)\n```", _md, re.S)
assert _m, "docs/prompts.md 中缺少 COMPOSE_PROMPT"
COMPOSE_PROMPT = _m.group(1)

RESEARCH_PATH = ROOT / "data" / "dev" / "research_result.json"
SELECT_PATH = ROOT / "data" / "dev" / "select_result.json"
ROUTE_PATH = ROOT / "data" / "dev" / "route_result.json"
OUT_PATH = ROOT / "data" / "dev" / "itinerary_result.json"

BANNED = ["节点", "检索", "证据", "模型", "AI", "接口", "数据库", "session",
          "已识别", "未识别", "匹配到", "你选择了", "你认可了", "按你的意思",
          "亲", "宝子", "绝绝子", "天花板", "```", "**"]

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


def collect_numbers(obj, out: set | None = None) -> set:
    """收集输入中出现过的数字（含取整形式），用于校验回复没有编造数字。"""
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
            collect_numbers(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            collect_numbers(v, out)
    return out


def main() -> None:
    for path in (RESEARCH_PATH, SELECT_PATH, ROUTE_PATH):
        if not path.exists():
            print(f"缺少 {path.relative_to(ROOT)}，请先运行前面步骤")
            return

    research = json.loads(RESEARCH_PATH.read_text(encoding="utf-8"))
    selected = json.loads(SELECT_PATH.read_text(encoding="utf-8"))
    route = json.loads(ROUTE_PATH.read_text(encoding="utf-8"))
    c = selected["constraints"]
    days = route.get("days") or []

    # 用选中景点坐标均值近似城市中心
    cand_by_id = {x["poi_id"]: x for x in research.get("candidates", []) if x.get("verified")}
    picked = [cand_by_id[p["poi_id"]] for p in selected.get("picks", []) if p["poi_id"] in cand_by_id]
    weather = {}
    if picked and c.get("start_date") and days:
        lat = sum(x["lat"] for x in picked) / len(picked)
        lng = sum(x["lng"] for x in picked) / len(picked)
        try:
            weather = fetch_daily_forecast(lat, lng, c["start_date"], len(days))
        except Exception as e:
            print(f"[警告] 天气查询失败，本次不使用天气：{e}")

    days_with_weather = []
    for d in days:
        w = weather.get(d.get("date")) if d.get("date") else None
        dd = dict(d)
        dd["weather"] = ({k: w[k] for k in ("text", "temp_min", "temp_max", "rain_prob", "sunrise", "sunset")}
                         if w else None)
        days_with_weather.append(dd)

    budget = build_budget({"days": days}, c)

    warnings = list(budget.get("warnings") or [])
    for d in days_with_weather:
        w = d.get("weather")
        if w and isinstance(w.get("rain_prob"), (int, float)) and w["rain_prob"] >= 50:
            warnings.append(f"{d['date']} 降水概率 {w['rain_prob']}%（{w['text']}），带伞；户外点可备替代安排")
    warnings.append("当前顺序未结合开放时间、日落与天气动态调整")

    assumptions = (list(route.get("assumptions") or []) + list(budget.get("assumptions") or [])
                   + ([f"天气来自 Open-Meteo（查询日 {date.today().isoformat()}）"] if weather else ["天气未获取"]))

    spot_count = sum(1 for d in days_with_weather for it in (d.get("items") or [])
                     if it.get("kind", "spot") == "spot" and it.get("segment") != "continue")
    itinerary_payload = {
        "city": c.get("city"),
        "start_date": c.get("start_date"),
        "days": len(days_with_weather),
        "spot_count": spot_count,
        "days_detail": [
            {
                "day": d["day"],
                "date": d["date"],
                "weather": d["weather"],
                "items": [
                    {"kind": it.get("kind", "spot"), "segment": it.get("segment"),
                     "name": it["name"], "arrive": it["arrive"],
                     "leave": it["leave"], "stay_min": it.get("stay_min"),
                     "travel_mode": it.get("travel_mode"), "travel_min": it.get("travel_min"),
                     "travel_km": it.get("travel_km")}
                    for it in d["items"]
                ],
            }
            for d in days_with_weather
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

    constraints_json = json.dumps(c, ensure_ascii=False)
    assumptions_json = json.dumps(assumptions, ensure_ascii=False)
    itinerary_json = json.dumps(itinerary_payload, ensure_ascii=False)
    prompt = Template(COMPOSE_PROMPT).substitute(
        constraints_json=constraints_json,
        assumptions_json=assumptions_json,
        itinerary_json=itinerary_json,
        diagnostics_json="null",
    )

    resp = client.chat.completions.create(
        model=os.environ["ZHIPU_MODEL"],
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2,
        max_tokens=500,
    )
    raw = (resp.choices[0].message.content or "").strip()
    try:
        data = load_llm_json(raw)
        assert isinstance(data, dict) and set(data) == {"reply"}, "顶层字段应只有 reply"
        reply = (data.get("reply") or "").strip()
        assert 1 <= len(reply) <= 120, f"回复长度不合规({len(reply)}字)"
        assert "\n" not in reply, "回复不应换行"
        for w in BANNED:
            assert w not in reply, f"回复出现禁用词「{w}」"
        allowed = collect_numbers({"c": c, "a": assumptions, "i": itinerary_payload})
        for num in re.findall(r"\d+", reply):
            assert num in allowed, f"回复出现输入外的数字「{num}」"
        if any(it.get("amount") is None for it in budget["items"]):
            assert any(k in reply for k in ("未核实", "未计入", "没算", "不含", "未包含", "另计")), \
                "门票/住宿未核实时，回复必须说明未计入费用"
    except Exception:
        print("\n[校验失败] 模型原始返回：\n" + raw)
        raise

    used_ev_ids = [ev for p in selected.get("picks", []) for ev in (p.get("evidence_ids") or [])]
    citations = []
    seen = set()
    for e in research.get("evidence", []):
        if e["ev_id"] in used_ev_ids and e["ev_id"] not in seen:
            seen.add(e["ev_id"])
            citations.append({k: e.get(k) for k in ("ev_id", "title", "url", "source_type",
                                                     "publish_date", "fetched_at", "is_stale")})
    lodgings = [
        {"name": x["name"], "area": x.get("area"), "price_range": x.get("price_range") or "未核实",
         "address": x.get("address"), "poi_id": x.get("poi_id"), "evidence_ids": x.get("evidence_ids") or []}
        for x in research.get("lodgings", []) if x.get("verified")
    ]

    result = {
        "generated_at": date.today().isoformat(),
        "constraints": c,
        "assumptions": assumptions,
        "days": days_with_weather,
        "budget": budget,
        "warnings": warnings,
        "reply": reply,
        "citations": citations,
        "lodgings": lodgings,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print("[天气]")
    for d in days_with_weather:
        w = d.get("weather")
        if w:
            print(f"  {d['date']}：{w['text']}，{w['temp_min']}–{w['temp_max']}℃，降水概率 {w['rain_prob']}%，"
                  f"日落 {w['sunset']}")
        else:
            print(f"  {d['date'] or '日期未定'}：未获取到天气")
    print("\n[预算]")
    for it in budget["items"]:
        amount = "未核实" if it["amount"] is None else f"¥{it['amount']}"
        print(f"  {it['category']}：{amount}（{it['note']}）")
    print(f"  合计：估算 ¥{budget['estimated_total']} / 预算 ¥{budget['budget_total']}，"
          f"差 ¥{budget['remaining_vs_budget']}（只含餐饮+市内交通估算）")
    print("\n[最终回复]")
    print("  " + reply)
    print("\n[提醒]")
    for w in warnings:
        print("  -", w)
    print(f"\n[已保存] {OUT_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
