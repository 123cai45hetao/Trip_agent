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


_CN_NUM = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
           "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_MONTH_TOKEN = r"(?:\d{1,2}|[一二三四五六七八九十]{1,3}|元)"
_DAY_TOKEN = r"(?:\d{1,2}|[一二三四五六七八九十]{1,3})"
_DATE_FULL = re.compile(r"(?<!\d)(\d{4})\s*[年\-/.]\s*(\d{1,2})\s*[月\-/.]\s*(\d{1,2})\s*[日号]?")
# “1月15 / 1月15号 / 一月15 / 一月十五 / 元月十五号”都算明确日期；“1月中旬”不算
_DATE_MD = re.compile(
    rf"(?<![\d一二三四五六七八九十])({_MONTH_TOKEN})\s*月\s*({_DAY_TOKEN})(?:\s*[日号])?(?!\d)"
)
_REL_MONTH_MD = re.compile(rf"(下个?月|本月|这个?月)\s*({_DAY_TOKEN})(?:\s*[日号])?(?!\d)")
# 裸日：“15号 / 25日”（避开“1日游 / 三日游”这类说法）
_BARE_DAY = re.compile(r"(?<![\d一二三四五六七八九十])(\d{1,2})\s*[日号](?![游程])")
_DATE_CUE = re.compile(
    r"(今天|明天|后天|大后天|周末|本周|这周|下周|周[一二三四五六日天]|星期|礼拜|"
    r"\d{4}\s*[年\-/.]|\d{1,2}\s*月|[一二三四五六七八九十]{1,3}\s*月|元月|"
    r"\d{1,2}\s*[日号](?!游|程)|[一二三四五六七八九十]{1,3}\s*[日号](?!游|程)|"
    r"元旦|春节|清明|劳动节|端午|中秋|国庆|上旬|中旬|下旬|"
    r"寒暑假?|月底|月初|下个?月|本月|这个?月|本月底)"
)
NO_BUDGET_CUES = ("不设预算", "不限预算", "预算不限", "不用管预算", "不用预算", "没有预算上限",
                  "预算没上限", "不差钱", "随便花", "预算不设限")


def _cn_to_int(token: str) -> int | None:
    """把 “一 / 十五 / 二十 / 三十一” 或阿拉伯数字转成整数；失败返回 None。"""
    s = str(token or "").strip()
    if not s:
        return None
    if s.isdigit():
        return int(s)
    if s == "元":
        return 1
    if s == "十":
        return 10
    if "十" in s:
        left, _, right = s.partition("十")
        if len(left) > 1 or len(right) > 1:
            return None
        tens = _CN_NUM.get(left) if left else 1
        ones = _CN_NUM.get(right) if right else 0
        if tens is None or ones is None:
            return None
        return tens * 10 + ones
    if len(s) == 1 and s in _CN_NUM:
        return _CN_NUM[s]
    return None


def has_date_cue(text: str) -> bool:
    """文本里是否出现过任何可用来推断日期的说法（含中文数字日期、模糊月旬）。"""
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


def _resolve_md_no_year(month: int, day: int, base: date) -> date | None:
    """没写年份的月日：取今天之后（含今天）最近的那一次，处理跨年。"""
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return None
    for y in (base.year, base.year + 1):
        try:
            dt = date(y, month, day)
        except ValueError:
            continue
        if dt >= base:
            return dt
    return None


def _next_day_of_month(base: date, day: int) -> date | None:
    """裸日（只说了几号）：本月还没过就是本月，否则顺延到下个月。"""
    if not (1 <= day <= 31):
        return None
    y, m = base.year, base.month
    for _ in range(12):
        try:
            dt = date(y, m, day)
        except ValueError:
            dt = None
        if dt and dt >= base:
            return dt
        m += 1
        if m > 12:
            m, y = 1, y + 1
    return None


def extract_future_date(text: str, today: str | None) -> str | None:
    """从文本里找明确的未来日期（模型漏抽/抽错时兜底）。

    支持：2027年1月9日 / 2027-01-09 / 1月15 / 1月15号 / 一月15 / 一月十五 / 元月15号 /
    下个月15号 / 本月25号 / 15号。模糊说法（1月中旬、月底）不猜具体日期，返回 None。
    """
    t = str(text or "")
    base = date.fromisoformat(today) if today else date.today()

    # 1) 带年份的完整日期；先把这些片段遮掉，避免 "2026年2月30日" 再被无年份规则自动改年份
    for m in _DATE_FULL.finditer(t):
        try:
            dt = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
        if dt >= base:
            return dt.isoformat()
    rest = _DATE_FULL.sub(" ", t)

    # 2) 月 + 日（无年份，月/日可为中文数字；"日/号"可省）
    for m in _DATE_MD.finditer(rest):
        month, day = _cn_to_int(m.group(1)), _cn_to_int(m.group(2))
        if month is None or day is None:
            continue
        dt = _resolve_md_no_year(month, day, base)
        if dt:
            return dt.isoformat()
    rest = _DATE_MD.sub(" ", rest)

    # 3) 本月 / 这个月 / 下个月 + 日
    for m in _REL_MONTH_MD.finditer(rest):
        day = _cn_to_int(m.group(2))
        if day is None:
            continue
        y, mo = base.year, base.month
        if m.group(1).startswith("下"):
            mo += 1
            if mo > 12:
                mo, y = 1, y + 1
        try:
            dt = date(y, mo, day)
        except ValueError:
            continue
        if dt >= base:
            return dt.isoformat()
    rest = _REL_MONTH_MD.sub(" ", rest)

    # 4) 只说“15号/25日”：顺延到最近一个未来日期
    for m in _BARE_DAY.finditer(rest):
        dt = _next_day_of_month(base, int(m.group(1)))
        if dt:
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
            raw = sd.strip()
            dt = None
            m = re.fullmatch(
                r"(\d{4})\s*[年\-/.]\s*(\d{1,2})\s*[月\-/.]\s*(\d{1,2})\s*[日号]?", raw
            )
            if m:
                try:
                    dt = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                except ValueError:
                    dt = None
            else:
                # 容忍模型输出无年份写法（"1月15日" / "一月15"）或日期时间尾巴
                norm = extract_future_date(raw, today)
                if norm:
                    dt = date.fromisoformat(norm)
            if dt is not None:
                base = date.fromisoformat(today) if today else date.today()
                if dt < base:
                    notes.append("提到的出发日期已经过去，请重新确认出发日期")
                else:
                    out["start_date"] = dt.isoformat()
                    ok = True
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
