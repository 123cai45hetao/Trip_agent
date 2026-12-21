import json

import pytest

from app.agent import kb_context, nodes, research
from app.knowledge import base as kb_base

SPOTS = {
    "广州": [
        {"name": "广州塔", "aliases": ["小蛮腰"], "category": "风景名胜",
         "activities": ["登塔看夜景", "拍照"], "tags": ["地标", "夜景", "出片"],
         "best_for": ["couple", "friends"]},
        {"name": "陈家祠", "aliases": [], "category": "历史建筑",
         "activities": ["看木雕"], "tags": ["历史", "文艺"], "best_for": ["solo", "family_elders"]},
    ],
}


def _result(title, url, snippet="", pub="2026-12-01"):
    return {"title": title, "url": url, "snippet": snippet, "media": "示例网",
            "publish_date": pub, "refer": "r"}


def test_city_spots_loader_and_reference(tmp_path, monkeypatch):
    path = tmp_path / "city_spots.json"
    path.write_text(json.dumps(SPOTS, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(kb_base, "CITY_SPOTS_PATH", path)
    kb_base.load_city_spots.cache_clear()
    try:
        assert [s["name"] for s in kb_base.get_city_spots("广州市")] == ["广州塔", "陈家祠"]
        assert kb_base.get_city_spots("新疆") == []
        ref = kb_base.get_reference_spots("新疆")
        assert ref["reference_city"] == "广州"
        assert ref["instruction"] == "参考以下广州的景点的选择方法，挑选新疆的若干条景点。"
        assert [s["name"] for s in ref["spots"]] == ["广州塔", "陈家祠"]
        assert ref["spots"][0]["activities"] == ["登塔看夜景", "拍照"]
    finally:
        kb_base.load_city_spots.cache_clear()


def test_kb_context_covered_vs_examples(monkeypatch):
    spots = SPOTS["广州"]
    monkeypatch.setattr(kb_context, "get_city_spots", lambda city: spots if city == "广州" else [])
    monkeypatch.setattr(kb_context, "get_reference_spots",
                        lambda city: {"reference_city": "广州",
                                      "instruction": "参考以下广州的景点的选择方法，挑选新疆的若干条景点。",
                                      "spots": [{"name": "广州塔"}]} if city == "新疆" else None)

    kb = kb_context.build_kb_context({"city": "广州"})
    assert kb["spots"] == spots and "examples" not in kb
    assert "examples" not in kb_context.knowledge_prompt_payload(kb)

    kb2 = kb_context.build_kb_context({"city": "新疆"})
    assert kb2["spots"] == [] and kb2["examples"]["reference_city"] == "广州"
    payload = kb_context.knowledge_prompt_payload(kb2)
    assert payload["examples"]["spots"] == [{"name": "广州塔"}]


def test_spot_keys_derives_short_names_and_aliases():
    assert research.spot_keys("广州塔", ["小蛮腰"], "广州") == ["广州塔", "小蛮腰"]
    assert research.spot_keys("杭州宋城", [], "杭州") == ["杭州宋城", "宋城"]
    assert research.spot_keys("西溪国家湿地公园", [], "杭州") == ["西溪国家湿地公园", "西溪"]
    assert research.spot_keys("千岛湖景区", [], "杭州") == ["千岛湖景区", "千岛湖"]
    assert research.spot_keys("断桥残雪", ["断桥"], "杭州") == ["断桥残雪", "断桥"]
    assert research.spot_keys("   ", [], "杭州") == []


def test_collect_spot_evidence_keeps_name_matching_results(monkeypatch):
    def fake_search(query, count=5):
        if "广州塔" in query:
            return [
                _result("广州塔游玩攻略", "https://example.com/a", "小蛮腰夜景"),
                _result("完全无关的文章", "https://example.com/b", "别的内容"),
                _result("广州塔门票", "https://example.com/a", "重复链接"),
            ]
        return []

    monkeypatch.setattr(research, "web_search", fake_search)
    spots = SPOTS["广州"]
    evidence, by_name = research.collect_spot_evidence("广州", spots)
    assert [e["url"] for e in evidence] == ["https://example.com/a"]
    assert by_name == {"广州塔": ["ev_0001"]}

    items = research.kb_candidate_items(spots, by_name)
    assert len(items) == 1
    item = items[0]
    assert item["name"] == "广州塔" and item["evidence_ids"] == ["ev_0001"]
    assert item["tags"] == ["地标", "夜景", "出片"]
    assert item["best_for"] == ["couple", "friends"]


def test_collect_spot_evidence_raises_when_all_requests_fail(monkeypatch):
    def boom(query, count=5):
        raise RuntimeError("博查搜索 HTTP 429: quota exceeded")

    monkeypatch.setattr(research, "web_search", boom)
    with pytest.raises(RuntimeError, match="429"):
        research.collect_spot_evidence("广州", SPOTS["广州"])


def test_verify_with_tencent_keeps_kb_attributes(monkeypatch):
    monkeypatch.setattr(research, "search_poi", lambda city, keyword, limit=5: [{
        "poi_id": "poi_gz", "name": "广州塔", "address": "海珠区", "category": "旅游景点:风景名胜",
        "district": "海珠区", "lat": 23.1, "lng": 113.3,
    }])
    items = [{
        "name": "广州塔", "summary": "登塔看夜景、拍照", "claim_type": "玩法",
        "evidence_ids": ["ev_0001"], "tags": ["地标"], "activities": ["登塔看夜景"],
        "best_for": ["couple"],
    }]
    out = research.verify_with_tencent("广州", items)
    assert len(out) == 1
    cand = out[0]
    assert cand["verified"] is True and cand["poi_id"] == "poi_gz"
    assert cand["tags"] == ["地标"] and cand["activities"] == ["登塔看夜景"]
    assert cand["best_for"] == ["couple"]


def test_node_research_covered_city_uses_kb_spots(monkeypatch):
    def fake_search(query, count=5):
        if "广州塔" in query:
            return [_result("广州塔游玩攻略", "https://example.com/a", "广州塔 夜景")]
        return []

    monkeypatch.setattr(research, "web_search", fake_search)
    out = nodes.node_research({
        "constraints": {"city": "广州", "days": 1, "party": "solo"},
        "kb": {"spots": SPOTS["广州"], "holiday": {}, "matched_terms": []},
    })
    assert out["stage"] == "research"
    assert sorted(out["search_queries"]) == sorted(["广州 广州塔", "广州 陈家祠"])
    assert [e["ev_id"] for e in out["evidence"]] == ["ev_0001"]
    assert len(out["raw_candidates"]) == 1
    item = out["raw_candidates"][0]
    assert item["name"] == "广州塔" and item["tags"] == ["地标", "夜景", "出片"]


def test_verify_with_tencent_matches_short_name():
    monkeypatch = pytest.MonkeyPatch()
    try:
        monkeypatch.setattr(research, "search_poi", lambda city, keyword, limit=5: [{
            "poi_id": "poi_qdh", "name": "千岛湖风景区", "address": "淳安县",
            "category": "旅游景点:国家级景点", "district": "淳安县",
            "lat": 29.6, "lng": 119.0,
        }])
        items = [{"name": "千岛湖景区", "summary": "看湖", "claim_type": "玩法",
                  "evidence_ids": ["ev_0001"], "aliases": []}]
        out = research.verify_with_tencent("杭州", items)
        assert out[0]["verified"] is True and out[0]["poi_id"] == "poi_qdh"
        assert out[0]["name"] == "千岛湖风景区"
        assert out[0]["aliases"] == ["千岛湖景区"]          # 原名保留，反馈点名时可命中
    finally:
        monkeypatch.undo()


def test_node_research_covered_city_keeps_all_kb_spots(monkeypatch):
    calls = []

    def fake_search(query, count=5):
        calls.append(query)
        name = query.split(" ", 1)[1]
        return [_result(f"{name}攻略", f"https://example.com/{name}", name)]

    monkeypatch.setattr(research, "web_search", fake_search)
    spots = SPOTS["广州"] + [
        {"name": f"点{i}", "aliases": [], "category": "公园",
         "activities": ["散步"], "tags": ["自然"], "best_for": []} for i in range(10)
    ]
    out = nodes.node_research({
        "constraints": {"city": "广州", "days": 2, "party": "couple"},
        "kb": {"spots": spots, "holiday": {}, "matched_terms": []},
    })
    spot_calls = [q for q in calls if "酒店" not in q and "民宿" not in q]
    assert len(spot_calls) == 12 and len(out["search_queries"]) == 12
    assert len(out["raw_candidates"]) == 12
