"""城市名校验（#4）：疑似错字先确认，不拿错名去检索；坚持原写法可放行。"""
from app.agent import city_check, llm, nodes


def test_suggest_city_typo_common_typos_and_non_typos():
    assert city_check.suggest_city_typo("杭洲") == "杭州"
    assert city_check.suggest_city_typo("深川") == "深圳"
    assert city_check.suggest_city_typo("成嘟") == "成都"
    assert city_check.suggest_city_typo("常沙") == "长沙"
    assert city_check.suggest_city_typo("西案") == "西安"
    assert city_check.suggest_city_typo("杭州") is None
    assert city_check.suggest_city_typo("拉萨") is None
    assert city_check.suggest_city_typo("西藏") is None      # 区域名不误判
    assert city_check.suggest_city_typo("川西") is None
    assert city_check.suggest_city_typo("东京") is None      # 常见境外目的地不误判
    assert city_check.suggest_city_typo("梧桐区") is None
    # 用户坚持原写法后不再拦
    assert city_check.suggest_city_typo("深川", rejected="深川") is None


def _mock_parse(monkeypatch, city):
    monkeypatch.setattr(nodes, "TODAY", "2026-12-24")
    monkeypatch.setattr(
        llm, "chat_json",
        lambda prompt, **kw: {
            "constraints": {"city": city, "days": 2, "start_date": "2026-12-26",
                            "budget_total": 3000, "party": "solo"},
            "assumptions": [],
        },
    )


def test_parse_suggests_typo_city_instead_of_going_to_search(monkeypatch):
    _mock_parse(monkeypatch, "深川")
    out = nodes.node_parse({
        "messages": [{"role": "user", "content": "12月26日去深川玩两天，预算3000，一个人"}],
    })
    assert out["constraints"]["city"] is None
    assert out["missing"] == ["city"]
    assert out["city_guess"] == "深圳" and out["city_suspect"] == "深川"


def test_parse_valid_city_is_untouched(monkeypatch):
    _mock_parse(monkeypatch, "杭州")
    out = nodes.node_parse({
        "messages": [{"role": "user", "content": "12月26日去杭州玩两天，预算3000，一个人"}],
    })
    assert out["constraints"]["city"] == "杭州"
    assert out["missing"] == []
    assert out["city_guess"] is None


def test_parse_accepts_affirmative_for_city_guess(monkeypatch):
    _mock_parse(monkeypatch, None)  # “对”本身抽不出城市，靠上一轮 city_guess
    out = nodes.node_parse({
        "messages": [
            {"role": "user", "content": "深川"},
            {"role": "user", "content": "对"},
        ],
        "constraints": {"city": None, "days": 2, "start_date": "2026-12-26",
                        "budget_total": 3000, "party": "solo"},
        "city_guess": "深圳",
        "city_suspect": "深川",
        "clarify_round": 1,
    })
    assert out["constraints"]["city"] == "深圳"
    assert out["missing"] == []
    assert out["city_guess"] is None


def test_parse_accepts_insisted_original_city(monkeypatch):
    _mock_parse(monkeypatch, "深川")
    out = nodes.node_parse({
        "messages": [
            {"role": "user", "content": "深川"},
            {"role": "user", "content": "就是深川"},
        ],
        "constraints": {"city": None, "days": 2, "start_date": "2026-12-26",
                        "budget_total": 3000, "party": "solo"},
        "city_guess": "深圳",
        "city_suspect": "深川",
        "clarify_round": 1,
    })
    assert out["constraints"]["city"] == "深川"   # 坚持原写法：放行，按未收录城市走检索
    assert out["missing"] == []
    assert out["city_guess"] is None


def test_clarify_question_asks_confirmation_for_typo_city(monkeypatch):
    captured = {}

    def fake_interrupt(payload):
        captured["payload"] = payload
        return "对"

    monkeypatch.setattr(nodes, "interrupt", fake_interrupt)
    out = nodes.node_clarify({"missing": ["city"], "clarify_round": 0, "city_guess": "深圳"})
    question = captured["payload"]["questions"][0]
    assert question["field"] == "city"
    assert "深圳" in question["text"] and "对" in question["text"]
    assert out["messages"] == [{"role": "user", "content": "对"}]
