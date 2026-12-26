"""v0.2 A 候选池规则排序单测（确定性、离线）。"""
import pytest

from app.agent import nodes, research, spot_rank


def _spot(name, *, aliases=None, category="公园", tags=None, best_for=None):
    return {
        "name": name,
        "aliases": list(aliases or []),
        "category": category,
        "activities": ["逛一逛"],
        "tags": list(tags or []),
        "best_for": list(best_for or []),
    }


def _spots(n=25):
    """蛇形 best_for：偶数只适合带娃、奇数只适合朋友，用来验证排序方向。"""
    out = []
    for i in range(n):
        out.append(_spot(
            f"景点{i:02d}",
            category="博物馆" if i % 5 == 1 else "公园",
            tags=["亲子"] if i % 2 == 0 else ["夜景"],
            best_for=["family_kids"] if i % 2 == 0 else ["friends"],
        ))
    return out


def test_spot_limit_matches_research_caps():
    assert spot_rank.SPOT_LIMIT == research.MAX_KB_EVIDENCE // research.KB_PER_SPOT_RESULTS
    assert spot_rank.SPOT_LIMIT == research.MAX_VERIFY_CANDIDATES


def test_must_go_ranks_first_and_matches_alias():
    spots = _spots(25)
    spots[-1]["aliases"] = ["小名"]
    ranked = spot_rank.rank_spots(spots, {"party": "friends", "interests": ["亲子"], "must_go": ["小名"]})
    assert ranked[0]["name"] == spots[-1]["name"]

    # 用户说全名、库里是简称（双向包含）也算命中
    short = [_spot("岳庙"), _spot("西湖")]
    ranked2 = spot_rank.rank_spots(short, {"must_go": ["岳王庙"]})
    assert ranked2[0]["name"] == "岳庙"
    assert spot_rank.is_must_go({"name": "西湖", "aliases": []}, ["西湖风景区"]) is True
    assert spot_rank.is_must_go({"name": "西湖", "aliases": []}, ["灵隐寺"]) is False


def test_party_match_ranks_ahead_of_unmatched():
    spots = [_spot("朋友点", best_for=["friends"]), _spot("长辈点", best_for=["family_elders"])]
    ranked = spot_rank.rank_spots(spots, {"party": "family_elders"})
    assert [s["name"] for s in ranked] == ["长辈点", "朋友点"]


def test_interest_matches_tags_and_category():
    spots = [
        _spot("普通公园", category="公园", tags=["自然"]),
        _spot("城市博物馆", category="博物馆", tags=[]),
        _spot("夜景地", category="公园", tags=["夜景", "出片"]),
        _spot("海滨海滩", category="海滩", tags=["海景"]),
    ]
    ranked = spot_rank.rank_spots(spots, {"interests": ["博物馆", "拍照", "海景"]})
    assert ranked[-1]["name"] == "普通公园"
    assert {s["name"] for s in ranked[:3]} == {"城市博物馆", "夜景地", "海滨海滩"}


def test_no_preferences_keeps_original_order():
    spots = _spots(25)
    for constraints in ({}, {"party": None, "interests": [], "must_go": []}, {"party": "unknown"}):
        ranked = spot_rank.spots_for_research(spots, constraints)
        assert [s["name"] for s in ranked] == [f"景点{i:02d}" for i in range(15)]


def test_spots_for_research_caps_at_15_and_rescues_new_spots():
    spots = _spots(25)
    constraints = {"party": "family_kids", "interests": ["亲子"], "must_go": []}
    picked = spot_rank.spots_for_research(spots, constraints)
    assert len(picked) == spot_rank.SPOT_LIMIT
    # 带娃适合的点在偶数位（含 15 名之后的新增点），应被提到前 15
    assert sum(1 for s in picked if "family_kids" in s["best_for"]) == 13
    assert any(int(s["name"].removeprefix("景点")) >= 15 for s in picked)


def test_switch_off_falls_back_to_original_order(monkeypatch):
    spots = _spots(25)
    monkeypatch.setenv("TRIPICK_SPOT_RANK", "off")
    assert spot_rank.ranking_enabled() is False
    picked = spot_rank.spots_for_research(spots, {"party": "family_kids", "interests": ["亲子"]})
    assert [s["name"] for s in picked] == [f"景点{i:02d}" for i in range(15)]

    monkeypatch.setenv("TRIPICK_SPOT_RANK", "1")
    assert spot_rank.ranking_enabled() is True


def _result(title, url, snippet=""):
    return {"title": title, "url": url, "snippet": snippet, "media": "示例网",
            "publish_date": "2026-12-01", "refer": "r"}


def test_node_research_only_searches_ranked_shortlist(monkeypatch):
    spots = _spots(25)
    calls = []

    def fake_search(query, count=5):
        calls.append(query)
        name = query.split(" ", 1)[1]
        return [_result(f"{name}攻略", f"https://example.com/{name}", name)]

    monkeypatch.setattr(research, "web_search", fake_search)
    out = nodes.node_research({
        "constraints": {"city": "杭州", "days": 2, "party": "family_kids",
                        "interests": ["亲子"], "must_go": ["景点24"]},
        "kb": {"spots": spots, "holiday": {}, "matched_terms": []},
    })
    spot_calls = [q for q in calls if "酒店" not in q and "民宿" not in q]
    assert len(spot_calls) == 15 and len(out["search_queries"]) == 15
    assert "杭州 景点24" in out["search_queries"]
    # 前一版会为 25 个景点都发检索词；现在只查排序后的 15 个
    assert len(out["raw_candidates"]) == 15
    names = [c["name"] for c in out["raw_candidates"]]
    assert "景点24" in names
    assert "景点23" not in names  # 朋友向、同分靠后，被挤出前 15
