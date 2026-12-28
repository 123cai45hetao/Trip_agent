"""第三步：从已核实的候选景点中选点，并生成带证据编号的推荐理由。

读取 data/dev/research_result.json，调用 SELECT_PROMPT，校验输出后保存 data/dev/select_result.json。
"""
import json
import os
import re
import sys
from pathlib import Path
from string import Template

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv(ROOT / ".env")

_md = (ROOT / "docs" / "prompts.md").read_text(encoding="utf-8")
_m = re.search(r"## 3\. `SELECT_PROMPT`.*?```text\n(.*?)\n```", _md, re.S)
assert _m, "docs/prompts.md 中缺少 SELECT_PROMPT"
SELECT_PROMPT = _m.group(1)

RESULT_PATH = ROOT / "data" / "dev" / "research_result.json"
OUT_PATH = ROOT / "data" / "dev" / "select_result.json"

BANNED = ["节点", "检索", "证据", "模型", "AI", "接口", "数据库", "session",
          "已识别", "未识别", "匹配到", "你选择了", "你认可了", "按你的意思",
          "亲", "宝子", "绝绝子", "天花板", "```"]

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


def per_day(party) -> int:
    """每天选点数量：一个人 4 个，带娃 / 带爸妈 2 个，其余 3 个。"""
    if party == "solo":
        return 4
    return 2 if party in ("family_kids", "family_elders") else 3


def build_inputs(result: dict) -> tuple[dict, list[dict], list[dict], int]:
    """整理 SELECT_PROMPT 所需输入：约束、候选池、证据、目标选点数。"""
    c = result["constraints"]
    verified = [x for x in result.get("candidates", []) if x.get("verified")]

    pool = []
    for x in verified:
        pool.append({
            "poi_id": x["poi_id"],
            "name": x["name"],
            "category": x.get("category"),
            "tags": list(x.get("tags") or []),
            "activities": list(x.get("activities") or []),
            "best_for": list(x.get("best_for") or []),
            "evidence_ids": list(x.get("evidence_ids") or []),
        })

    used_ev = {ev for x in verified for ev in (x.get("evidence_ids") or [])}
    ev_for_prompt = []
    by_id = {e["ev_id"]: e for e in result.get("evidence", [])}
    for e in result.get("evidence", []):
        if e["ev_id"] in used_ev:
            ev_for_prompt.append({
                "ev_id": e["ev_id"],
                "title": e["title"],
                "url": e["url"],
                "snippet": e["snippet"][:400],
                "source_type": e.get("source_type", "web"),
                "is_stale": e.get("is_stale", False),
            })
    # 候选引用的证据必须全部存在
    missing = used_ev - set(by_id)
    assert not missing, f"候选引用了不存在的证据: {sorted(missing)}"

    days = c.get("days") or 1
    target = min(len(pool), max(1, days * per_day(c.get("party"))))
    return c, pool, ev_for_prompt, target


def validate_selection(data: dict, pool: list[dict], evidence: list[dict],
                       constraints: dict, target: int) -> None:
    """校验选点结果：数量、poi_id、必去点、证据编号、理由长度与数字来源。"""
    assert isinstance(data, dict) and set(data) == {"picks", "summary"}, "顶层字段应为 picks / summary"
    picks = data["picks"]
    assert isinstance(picks, list), "picks 应为数组"
    assert len(picks) == target, f"选了 {len(picks)} 个，期望 {target} 个"

    pool_by_id = {p["poi_id"]: p for p in pool}
    ids = [p.get("poi_id") for p in picks]
    assert len(ids) == len(set(ids)), "poi_id 有重复"
    assert set(ids) <= set(pool_by_id), "选了候选池外 / 未核实的地点"

    # 必去点只要在候选池里就必须入选
    must_go = constraints.get("must_go") or []
    for spot in must_go:
        for p in pool:
            if spot and (spot in p["name"] or p["name"] in spot):
                assert p["poi_id"] in ids, f"必去点「{spot}」未被选中"

    all_text = json.dumps({"pool": pool, "evidence": evidence, "constraints": constraints},
                          ensure_ascii=False)
    allowed_nums = set(re.findall(r"\d+", all_text))

    for p in picks:
        assert set(p) == {"poi_id", "reason", "evidence_ids"}, f"pick 字段不正确: {list(p)}"
        reason = (p.get("reason") or "").strip()
        assert 5 <= len(reason) <= 60, f"理由长度不合规({len(reason)}字): {reason}"
        for w in BANNED:
            assert w not in reason, f"理由出现禁用词「{w}」: {reason}"
        evs = p.get("evidence_ids") or []
        assert evs, "理由缺少 evidence_ids"
        allowed_ev = set(pool_by_id[p["poi_id"]]["evidence_ids"])
        assert set(evs) <= allowed_ev, f"{p['poi_id']} 引用了不属于它的证据 {set(evs) - allowed_ev}"
        for num in re.findall(r"\d+", reason):
            assert num in allowed_nums, f"理由出现输入外的数字「{num}」: {reason}"

    summary = (data.get("summary") or "").strip()
    assert 1 <= len(summary) <= 50, f"summary 长度不合规: {len(summary)}"
    for w in BANNED:
        assert w not in summary, f"summary 出现禁用词「{w}」"


def main() -> None:
    if not RESULT_PATH.exists():
        print(f"找不到 {RESULT_PATH}，请先运行 scripts/flow_research.py")
        return

    result = json.loads(RESULT_PATH.read_text(encoding="utf-8"))
    constraints, pool, ev_for_prompt, target = build_inputs(result)
    assumptions = result.get("assumptions") or []

    print(f"已核实候选景点 {len(pool)} 个，计划选 {target} 个"
          f"（{constraints.get('days')} 天 × 每天 {per_day(constraints.get('party'))} 个）")
    for p in pool:
        print(f"  - {p['poi_id']} | {p['name']} | {p['category']}")

    prompt = Template(SELECT_PROMPT).substitute(
        constraints_json=json.dumps(constraints, ensure_ascii=False),
        assumptions_json=json.dumps(assumptions, ensure_ascii=False),
        candidates_json=json.dumps(pool, ensure_ascii=False),
        evidence_json=json.dumps(ev_for_prompt, ensure_ascii=False),
        diagnostics_json="null",
        pick_target=str(target),
        feedback_json="null",
        locks_json="[]",
    )
    for ph in ("$constraints_json", "$candidates_json", "$evidence_json",
               "$diagnostics_json", "$pick_target", "$assumptions_json", "$feedback_json",
               "$locks_json"):
        assert ph not in prompt, f"占位符未替换: {ph}"

    resp = client.chat.completions.create(
        model=os.environ["ZHIPU_MODEL"],
        messages=[{"role": "user", "content": prompt}],
        temperature=0.1,
        max_tokens=1800,
    )
    raw = (resp.choices[0].message.content or "").strip()
    if resp.choices[0].finish_reason == "length":
        print("[警告] 模型输出被 max_tokens 截断，JSON 可能不完整")
    try:
        data = load_llm_json(raw)
        validate_selection(data, pool, ev_for_prompt, constraints, target)
    except Exception:
        print("\n[校验失败] 模型原始返回：\n" + raw)
        raise

    name_by_id = {p["poi_id"]: p["name"] for p in pool}
    print(f"\n[选中] {len(data['picks'])} 个")
    for i, p in enumerate(data["picks"], 1):
        print(f"  {i}. {name_by_id[p['poi_id']]}（{p['poi_id']}）")
        print(f"     理由：{p['reason']}  证据：{','.join(p['evidence_ids'])}")
    print("\n[总体取舍]", data["summary"])

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps({
        "constraints": constraints,
        "assumptions": assumptions,
        "pick_target": target,
        "picks": data["picks"],
        "summary": data["summary"],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[已保存] {OUT_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
