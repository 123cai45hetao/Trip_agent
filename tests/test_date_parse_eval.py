"""日期抽取评测集（规则层 + parse 节点）——固定 today，避免随系统时间漂移。

每次改日期解析/提示词，先跑这一组全绿，再看线上解析结果。
"""
import pytest

from app.agent import llm, nodes
from app.agent.constraints import (
    extract_future_date,
    has_date_cue,
    sanitize_constraints,
)

TODAY = "2026-12-23"


@pytest.mark.parametrize(
    "text, expected",
    [
        # 明确日期
        ("2027年1月15日去西藏", "2027-01-15"),
        ("2027-01-15 出发", "2027-01-15"),
        ("2027/1/15 出发", "2027-01-15"),
        ("2026年12月25日", "2026-12-25"),
        # 无年份 + 省略“日/号” + 中文数字
        ("1月15号", "2027-01-15"),
        ("1月15日", "2027-01-15"),
        ("1月15", "2027-01-15"),
        ("一月15", "2027-01-15"),
        ("一月十五", "2027-01-15"),
        ("一月十五号出发", "2027-01-15"),
        ("元月15号", "2027-01-15"),
        ("12月25", "2026-12-25"),
        ("12月25号 预算3000", "2026-12-25"),
        # 相对月份
        ("下个月15号出发", "2027-01-15"),
        ("下月15", "2027-01-15"),
        ("这个月25号", "2026-12-25"),
        ("本月25日", "2026-12-25"),
        # 裸日：最近一个未来日期
        ("15号", "2027-01-15"),
        ("25号", "2026-12-25"),
        ("5号", "2027-01-05"),
        # 模糊时段不猜具体日期
        ("1月中旬", None),
        ("一月上旬", None),
        ("月底", None),
        ("下个月", None),
        ("1月中旬去西藏", None),
        # 已过去 / 非法 / 非日期表达
        ("2025年10月1日去成都", None),
        ("2026年2月30日去深圳", None),
        ("1日游", None),
        ("三日游", None),
        ("预算2500，玩5天，一个人", None),
        # 多个日期取第一个可解析的未来日期
        ("1月15号或者2月20号都行", "2027-01-15"),
    ],
)
def test_extract_future_date_eval(text, expected):
    assert extract_future_date(text, TODAY) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("一月十五", True),
        ("一月15", True),
        ("1月15", True),
        ("1月15号", True),
        ("下个月15号", True),
        ("15号", True),
        ("1月中旬", True),
        ("预算2500，玩5天", False),
        ("1日游", False),
        ("三日游", False),
    ],
)
def test_date_cue_eval(text, expected):
    assert has_date_cue(text) is expected


def test_sanitize_normalizes_non_iso_date_strings():
    c1, n1 = sanitize_constraints({"start_date": "2027/1/15"}, TODAY)
    assert c1["start_date"] == "2027-01-15" and not n1
    c2, n2 = sanitize_constraints({"start_date": "一月15"}, TODAY)
    assert c2["start_date"] == "2027-01-15" and not n2
    c3, n3 = sanitize_constraints({"start_date": "2026-01-15"}, TODAY)
    assert c3["start_date"] is None and any("已经过去" in x for x in n3)


def _fake_llm_null_date(prompt, **kw):
    return {
        "constraints": {"city": "西藏", "days": 5, "start_date": None,
                        "budget_total": 2500, "party": "solo",
                        "interests": [], "must_go": []},
        "assumptions": [],
    }


def test_parse_accepts_chinese_date_answer_after_two_rounds(monkeypatch):
    """复现截图场景：1月中旬 → 追问两轮后用户答“一月15”，不能再 aborted。"""
    monkeypatch.setattr(nodes, "TODAY", TODAY)
    monkeypatch.setattr(llm, "chat_json", _fake_llm_null_date)
    out = nodes.node_parse({
        "constraints": {"city": "西藏", "days": 5, "start_date": None,
                        "budget_total": 2500, "party": "solo",
                        "interests": [], "must_go": []},
        "clarify_round": 2,
        "messages": [
            {"role": "user", "content": "1月中旬想去西藏玩，预算只有2500，深圳到西藏，硬座直达。"},
            {"role": "user", "content": "玩5天；一个人；1月中旬去。"},
            {"role": "user", "content": "一月15"},
        ],
    })
    assert out["error"] is None
    assert out["constraints"]["start_date"] == "2027-01-15"
    assert out["missing"] == []


def test_parse_fixes_model_past_year_for_chinese_date(monkeypatch):
    """模型把“一月15”理解成 2026-01-15（已过去）时，规则兜底改到最近未来日期且不残留误报。"""
    monkeypatch.setattr(nodes, "TODAY", TODAY)
    monkeypatch.setattr(
        llm, "chat_json",
        lambda prompt, **kw: {
            "constraints": {"city": "西藏", "days": 5, "start_date": "2026-01-15",
                            "budget_total": 2500, "party": "solo",
                            "interests": [], "must_go": []},
            "assumptions": [],
        },
    )
    out = nodes.node_parse({
        "constraints": {"city": "西藏", "days": 5, "start_date": None,
                        "budget_total": 2500, "party": "solo",
                        "interests": [], "must_go": []},
        "clarify_round": 1,
        "messages": [{"role": "user", "content": "一月15"}],
    })
    assert out["constraints"]["start_date"] == "2027-01-15"
    assert out["error"] is None
    assert not any("已经过去" in a for a in out["assumptions"])
