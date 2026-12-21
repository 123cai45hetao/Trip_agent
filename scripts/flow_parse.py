"""第一步：抽取行程约束；必填项缺失时按固定问句追问补全（最多 2 轮）。"""
import json
import os
import re
from pathlib import Path
from string import Template

from dotenv import load_dotenv
from openai import OpenAI

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

# 提示词统一维护在 docs/prompts.md，启动时读取
_md = (ROOT / "docs" / "prompts.md").read_text(encoding="utf-8")
_m = re.search(r"## 1\. `PARSE_PROMPT`.*?```text\n(.*?)\n```", _md, re.S)
assert _m, "docs/prompts.md 中缺少 PARSE_PROMPT"
PARSE_PROMPT = _m.group(1)

TODAY = "2026-12-16"          # 样例基准日（固定，保证结果可复现）
MAX_CLARIFY_ROUNDS = 2

# 必填字段，缺失时追问
CORE_FIELDS = ["city", "days", "start_date", "budget_total", "party"]

# 约束字段全集与默认值
DEFAULT_CONSTRAINTS = {
    "city": None, "days": None, "start_date": None,
    "budget_total": None, "party": None, "pace": None,
    "interests": [], "must_go": [],
}

# 字段 -> 追问文案
SLOT_QUESTIONS = {
    "city": "您想去哪个城市呀？",
    "days": "您打算玩几天呢？",
    "start_date": "您大概哪天出发比较合适？",
    "budget_total": "这次总预算大概多少呢？（含住宿和交通，我好帮您把花销算准）",
    "party": "这次您是一个人，还是和谁一起呀？（一个人 / 情侣 / 朋友 / 带娃 / 带爸妈）",
}


def derive_pace(party) -> str:
    """按同行人推导节奏：带娃 / 带爸妈为 relaxed，其余 normal。"""
    return "relaxed" if party in ("family_kids", "family_elders") else "normal"


client = OpenAI(
    api_key=os.environ["ZHIPU_API_KEY"],
    base_url=os.environ.get("ZHIPU_BASE_URL", "https://open.bigmodel.cn/api/paas/v4/"),
)


def load_llm_json(raw: str) -> dict:
    """解析模型返回的 JSON，允许外层带 ```json 代码块。"""
    t = raw.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1].rstrip()
        if t.endswith("```"):
            t = t[:-3]
    return json.loads(t)


def parse_once(user_text: str, prev_constraints: dict) -> dict:
    """用 PARSE_PROMPT 抽取约束：输入用户原话与已有约束，返回模型结果。"""
    prompt = Template(PARSE_PROMPT).substitute(
        today=TODAY,
        constraints_json=json.dumps(prev_constraints, ensure_ascii=False),
        user_text=user_text,
    )
    assert "$today" not in prompt and "$constraints_json" not in prompt, "占位符未替换"

    resp = client.chat.completions.create(
        model=os.environ["ZHIPU_MODEL"],
        messages=[{"role": "user", "content": prompt}],
        temperature=0.1,
        max_tokens=800,
    )
    raw = (resp.choices[0].message.content or "").strip()
    try:
        return load_llm_json(raw)
    except Exception:
        print("\n[解析失败] 模型原始返回：\n" + raw)
        raise


def merge_constraints(prev: dict, new: dict) -> dict:
    """合并新旧约束：以旧值为底，新值非空才覆盖，防止模型漏抄旧字段时把已有条件清空。"""
    out = {**DEFAULT_CONSTRAINTS, **prev}
    for k, v in (new or {}).items():
        if k not in DEFAULT_CONSTRAINTS:
            continue
        if isinstance(DEFAULT_CONSTRAINTS[k], list):   # interests / must_go
            if v:
                out[k] = v
        elif v is not None:
            out[k] = v
    return out


def compute_missing(c: dict, assumptions: list) -> list:
    """按必填字段重算仍未确定的项，不依赖模型返回的 missing。"""
    joined = "".join(assumptions or [])
    return [
        k for k in CORE_FIELDS
        if c.get(k) is None and not (k == "budget_total" and "未设预算上限" in joined)
    ]


def dedupe(items: list) -> list:
    out = []
    for x in items:
        if x and x not in out:
            out.append(x)
    return out


def show(constraints: dict, missing: list, assumptions: list) -> None:
    print("\n[当前条件]")
    print(json.dumps(constraints, ensure_ascii=False, indent=2))
    print("还缺：", "、".join(missing) if missing else "无（齐了）")
    if assumptions:
        print("假设：")
        for a in assumptions:
            print("  -", a)


def run_turn(text: str, state: dict) -> list:
    """处理一轮用户输入：调模型 -> 合并 -> 重算 missing -> 输出。返回剩余缺失项。"""
    data = parse_once(text, state["constraints"])
    merged = merge_constraints(state["constraints"], data.get("constraints") or {})
    merged["pace"] = derive_pace(merged.get("party"))
    assumptions = dedupe(state["assumptions"] + list(data.get("assumptions") or []))
    missing = compute_missing(merged, assumptions)

    state["constraints"] = merged
    state["assumptions"] = assumptions
    show(merged, missing, assumptions)
    return missing


def main() -> None:
    try:
        user_text = input("你：").strip()
    except EOFError:
        print("没有输入，结束。")
        return
    if not user_text:
        print("没有输入，结束。")
        return

    state = {"constraints": {}, "assumptions": []}
    missing = run_turn(user_text, state)
    rounds = 0

    while missing:
        if rounds >= MAX_CLARIFY_ROUNDS:
            print(f"\n已追问 {MAX_CLARIFY_ROUNDS} 轮，还缺：{'、'.join(missing)}，先到这里。")
            return
        rounds += 1

        print(f"\n还差几项，想跟您确认一下（第 {rounds}/{MAX_CLARIFY_ROUNDS} 轮）：")
        for field in missing:
            print("  -", SLOT_QUESTIONS.get(field, f"还缺 {field}，请补充："))

        try:
            reply = input("你：").strip()
        except EOFError:
            print("\n没有输入，结束。")
            return
        if not reply:
            print("没有输入，结束。")
            return

        missing = run_turn(reply, state)

    print("\n条件齐了，可以进入下一步。")


if __name__ == "__main__":
    main()
