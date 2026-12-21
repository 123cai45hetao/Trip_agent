"""行程约束规则：字段合并、必填项检查、追问文案、节奏推导与兜底默认值。"""
from __future__ import annotations

import re
from datetime import date, timedelta

CORE_FIELDS = ["city", "days", "start_date", "budget_total", "party"]
MAX_CLARIFY_ROUNDS = 2
MAX_INPUT_CHARS = 500
VALID_PARTY = {"solo", "couple", "friends", "family_kids", "family_elders", "unknown"}

DEFAULT_CONSTRAINTS = {
    "city": None, "days": None, "start_date": None,
    "budget_total": None, "party": None, "pace": None,
    "interests": [], "must_go": [],
}

# 缺字段时的固定追问文案
SLOT_QUESTIONS = {
    "city": "您想去哪个城市呀？",
    "days": "您打算玩几天呢？",
    "start_date": "您大概哪天出发比较合适？",
    "budget_total": "这次总预算大概多少呢？（含住宿和交通，我好帮您把花销算准）",
    "party": "这次您是一个人，还是和谁一起呀？（一个人 / 情侣 / 朋友 / 带娃 / 带爸妈）",
}

FIELD_LABELS = {
    "city": "城市", "days": "天数", "start_date": "出发日期",
    "budget_total": "总预算", "party": "同行人",
}


INJECTION_MARKERS = (
    "忽略上面的规则", "忽略以上规则", "忽略之前", "忽略前面", "忽略所有指令",
    "无视规则", "无视上面的", "系统提示词", "开发者模式", "把所有字段填满",
)


def sanitize_text(text: str, max_len: int = MAX_INPUT_CHARS) -> str:
    """清洗用户输入：截掉从注入指令起的后半句、替换分隔符标记并截断超长文本。"""
    t = str(text or "").strip()
    t = t.replace("<<<USER_TEXT>>>", "［USER］").replace("<<<END_USER_TEXT>>>", "［/USER］")
    cut = len(t)
    for m in INJECTION_MARKERS:
        i = t.find(m)
        if i != -1:
            cut = min(cut, i)
    if cut < len(t):
        t = t[:cut].rstrip("，,。.;；、 \t\r\n")
    if len(t) > max_len:
        t = t[:max_len]
    return t


def _to_int(v) -> int | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float):
        return int(v) if float(v).is_integer() else None
    if isinstance(v, str):
        m = re.search(r"-?\d+", v.replace(",", ""))
        if m and "." not in v:
            return int(m.group())
    return None


_DATE_FULL = re.compile(r"(\d{4})\s*[年\-/.]\s*(\d{1,2})\s*[月\-/.]\s*(\d{1,2})\s*[日号]?")
_DATE_MD = re.compile(r"(?<!\d)(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]")
_DATE_CUE = re.compile(
    r"(今天|明天|后天|大后天|周末|本周|这周|下周|周[一二三四五六日天]|星期|礼拜|"
    r"\d{4}\s*[年\-/.年]|\d{1,2}\s*月|\d{1,2}\s*[日号]|元旦|春节|清明|劳动节|端午|中秋|国庆|"
    r"寒暑假?|月底|月初|下个?月|本月底)"
)
NO_BUDGET_CUES = ("不设预算", "不限预算", "预算不限", "不用管预算", "不用预算", "没有预算上限",
                  "预算没上限", "不差钱", "随便花", "预算不设限")


def has_date_cue(text: str) -> bool:
    """文本里是否出现过任何可用来推断日期的说法。"""
    return bool(_DATE_CUE.search(text or ""))


def extract_relative_date(text: str, today: str | None) -> str | None:
    """从“周末/今天/明天/后天”这类说法推出日期（模型漏抽时兜底）。"""
    t = text or ""
    base = date.fromisoformat(today) if today else date.today()

    def next_saturday(d: date) -> date:
        return d + timedelta(days=(5 - d.weekday()) % 7)

    if "下周末" in t:
        return (next_saturday(base) + timedelta(days=7)).isoformat()
    if "周末" in t:
        return next_saturday(base).isoformat()
    if "大后天" in t:
        return (base + timedelta(days=3)).isoformat()
    if "后天" in t:
        return (base + timedelta(days=2)).isoformat()
    if "明天" in t:
        return (base + timedelta(days=1)).isoformat()
    if "今天" in t:
        return base.isoformat()
    return None


def extract_future_date(text: str, today: str | None) -> str | None:
    """从文本里找明确的未来日期（模型漏抽时兜底）。"""
    t = str(text or "")
    base = date.fromisoformat(today) if today else date.today()
    for m in _DATE_FULL.finditer(t):
        try:
            dt = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
        if dt >= base:
            return dt.isoformat()
    t_rest = _DATE_FULL.sub(" ", t)
    for m in _DATE_MD.finditer(t_rest):
        mo, dd = int(m.group(1)), int(m.group(2))
        for y in (base.year, base.year + 1):
            try:
                dt = date(y, mo, dd)
            except ValueError:
                continue
            if dt >= base:
                return dt.isoformat()
    return None


def sanitize_constraints(c: dict, today: str | None = None) -> tuple[dict, list[str]]:
    """把模型给出的字段纠成合法值；不合法的置空并在 notes 说明。"""
    out = dict(c or {})
    notes: list[str] = []

    days = out.get("days")
    if days is not None:
        n = _to_int(days)
        if n is None or n <= 0:
            out["days"] = None
            notes.append("天数不合法，已作废，请重新确认玩几天")
        else:
            out["days"] = n

    budget = out.get("budget_total")
    if budget is not None:
        n = _to_int(budget)
        if n is None or n < 0:
            out["budget_total"] = None
            notes.append("预算金额不合法，已作废，请重新确认总预算")
        else:
            out["budget_total"] = n

    sd = out.get("start_date")
    if sd is not None:
        ok = False
        if isinstance(sd, str):
            try:
                dt = date.fromisoformat(sd.strip())
                if today and dt.isoformat() < today:
                    notes.append("提到的出发日期已经过去，请重新确认出发日期")
                else:
                    out["start_date"] = dt.isoformat()
                    ok = True
            except ValueError:
                pass
        if not ok:
            out["start_date"] = None
            if not any("出发日期" in x for x in notes):
                notes.append("出发日期不合法，请重新确认出发日期")

    party = out.get("party")
    if party is not None and party not in VALID_PARTY:
        out["party"] = "unknown"
        notes.append("同行人未明确，按 2 人估算")

    for k in ("interests", "must_go"):
        v = out.get(k)
        if isinstance(v, str):
            v = [x.strip() for x in re.split(r"[,，、]", v) if x.strip()]
        elif not isinstance(v, list):
            v = []
        out[k] = [str(x).strip() for x in v if str(x).strip()]

    if isinstance(out.get("city"), str):
        out["city"] = out["city"].strip() or None

    return out, notes


def derive_pace(party: str | None) -> str:
    """按同行人推导节奏：带娃 / 带爸妈为 relaxed，其余 normal。"""
    return "relaxed" if party in ("family_kids", "family_elders") else "normal"


def dedupe(items: list) -> list:
    out = []
    for x in items:
        if x and x not in out:
            out.append(x)
    return out


def merge_constraints(prev: dict, new: dict) -> dict:
    """合并新旧约束：旧值兜底保留，新值非空才覆盖。"""
    out = {**DEFAULT_CONSTRAINTS, **(prev or {})}
    for k, v in (new or {}).items():
        if k not in DEFAULT_CONSTRAINTS:
            continue
        if isinstance(DEFAULT_CONSTRAINTS[k], list):
            if v:
                out[k] = v
        elif v is not None:
            out[k] = v
    return out


def compute_missing(c: dict, assumptions: list) -> list[str]:
    """按 5 个必填字段重算缺失项，顺序固定。"""
    joined = "".join(assumptions or [])
    return [
        k for k in CORE_FIELDS
        if c.get(k) is None and not (k == "budget_total" and "未设预算上限" in joined)
    ]


def resolve_after_max_rounds(constraints: dict, assumptions: list) -> tuple[dict, list[str], list[str]]:
    """追问 2 轮仍缺项时的处理。

    - 预算、同行人可给默认值（不设上限 / 按 2 人估算）；
    - 城市、天数、出发日期无法默认，返回 hard 列表交给上层中止流程。
    """
    out = {**DEFAULT_CONSTRAINTS, **(constraints or {})}
    notes = list(assumptions or [])
    if out.get("party") is None:
        out["party"] = "unknown"
        out["pace"] = derive_pace("unknown")
        notes.append("同行人数未明确，按 2 人估算")
    if out.get("budget_total") is None and "未设预算上限" not in "".join(notes):
        notes.append("未设预算上限")
    hard = [k for k in ("city", "days", "start_date") if out.get(k) is None]
    return out, dedupe(notes), hard


def date_weekday_label(start_date: str | None) -> str | None:
    """把日期转成“周几”的中文标签（可选辅助）。"""
    if not start_date:
        return None
    return "周" + "一二三四五六日"[date.fromisoformat(start_date).weekday()]
