"""P5：检索缓存 + 景点证据并发 的行为单测（离线、确定性）。"""
import threading
import time

import pytest

from app.agent import research
from app.providers import search_cache


def _result(title, url, snippet=None):
    return {"title": title, "url": url, "snippet": snippet or title, "media": "示例网",
            "publish_date": "2026-12-01", "refer": "r"}


def _enable_cache(monkeypatch, tmp_path):
    monkeypatch.setenv("TRIPICK_SEARCH_CACHE", "on")
    monkeypatch.setenv("TRIPICK_SEARCH_CACHE_PATH", str(tmp_path / "cache.sqlite"))


def test_cache_module_hit_miss_and_expiry(monkeypatch, tmp_path):
    _enable_cache(monkeypatch, tmp_path)
    assert search_cache.enabled() is True
    assert search_cache.get("k") is None
    search_cache.set("k", {"a": [1, 2]}, 60)
    assert search_cache.get("k") == {"a": [1, 2]}
    # 过期即视为未命中
    search_cache.set("short", "v", 0.01)
    time.sleep(0.03)
    assert search_cache.get("short") is None
    # ttl <= 0 不写
    search_cache.set("never", "v", 0)
    assert search_cache.get("never") is None


def test_cache_disabled_switch(monkeypatch, tmp_path):
    monkeypatch.setenv("TRIPICK_SEARCH_CACHE", "off")
    assert search_cache.enabled() is False


def test_bocha_search_is_cached_and_failures_are_not(monkeypatch, tmp_path):
    _enable_cache(monkeypatch, tmp_path)
    calls = []

    def fake_search(query, count=5):
        calls.append(query)
        if "坏" in query:
            raise RuntimeError("博查 429 quota")
        return [_result("杭州 西湖 攻略", "https://example.com/a")]

    monkeypatch.setattr(research, "web_search", fake_search)
    evidence, by_name = research.collect_spot_evidence(
        "杭州", [{"name": "西湖", "aliases": [], "category": "风景名胜"}], workers=1)
    assert len(evidence) == 1 and calls == ["杭州 西湖"]
    # 同城同景点再搜：命中缓存，不再调博查
    evidence2, _ = research.collect_spot_evidence(
        "杭州", [{"name": "西湖", "aliases": [], "category": "风景名胜"}], workers=1)
    assert [e["url"] for e in evidence2] == [e["url"] for e in evidence] and calls == ["杭州 西湖"]
    # 异常不缓存：失败后下一次仍会真正重试
    with pytest.raises(RuntimeError, match="429"):
        research.collect_evidence(["坏查询"], count=1)
    with pytest.raises(RuntimeError, match="429"):
        research.collect_evidence(["坏查询"], count=1)
    assert calls.count("坏查询") == 2


def test_poi_search_is_cached_and_errors_still_surface(monkeypatch, tmp_path):
    _enable_cache(monkeypatch, tmp_path)
    calls = []

    def fake_poi(city, keyword, limit=5):
        calls.append(keyword)
        if keyword == "会崩的店":
            raise RuntimeError("腾讯地点搜索失败: status=121 此key每日调用量已达到上限")
        return [{"poi_id": "poi_1", "name": "西湖", "address": "杭州", "category": "旅游景点:风景名胜",
                 "district": "西湖区", "lat": 30.2, "lng": 120.1}]

    monkeypatch.setattr(research, "search_poi", fake_poi)
    spots = [{"name": "西湖", "summary": "逛湖", "claim_type": "玩法", "evidence_ids": ["ev_0001"]}]
    first = research.verify_with_tencent("杭州", spots)
    second = research.verify_with_tencent("杭州", spots)
    assert first[0]["verified"] and second[0]["verified"]
    assert calls == ["西湖"]  # 第二次核实走缓存

    # 住宿核实会把异常记进 report 而不是抛出；直接测缓存包装层：失败不进缓存、每次仍真正去查
    with pytest.raises(RuntimeError, match="status=121"):
        research._search_poi_cached("杭州", "会崩的店", limit=5)
    with pytest.raises(RuntimeError, match="status=121"):
        research._search_poi_cached("杭州", "会崩的店", limit=5)
    assert calls.count("会崩的店") == 2


def test_collect_spot_evidence_parallel_keeps_order_and_semantics(monkeypatch):
    monkeypatch.setenv("TRIPICK_SEARCH_CACHE", "off")
    active = 0
    max_active = 0
    lock = threading.Lock()
    calls = []

    def fake_search(query, count=5):
        nonlocal active, max_active
        name = query.split(" ", 1)[1]
        with lock:
            active += 1
            max_active = max(max_active, active)
            calls.append(name)
        time.sleep(0.05)
        with lock:
            active -= 1
        return [_result(f"{name}攻略", f"https://example.com/{name}", name)]

    monkeypatch.setattr(research, "web_search", fake_search)
    spots = [{"name": f"点{i}", "aliases": [], "category": "公园"} for i in range(6)]
    evidence, by_name = research.collect_spot_evidence("杭州", spots, workers=3)

    assert max_active >= 2  # 确实并发，而不是串行
    assert len(calls) == 6
    # 证据与编号仍按景点原顺序，不因并发乱序
    assert [e["title"] for e in evidence] == [f"点{i}攻略" for i in range(6)]
    assert [e["ev_id"] for e in evidence] == [f"ev_{i + 1:04d}" for i in range(6)]
    assert list(by_name) == [f"点{i}" for i in range(6)]


def test_collect_spot_evidence_partial_failure_still_returns_others(monkeypatch):
    monkeypatch.setenv("TRIPICK_SEARCH_CACHE", "off")

    def fake_search(query, count=5):
        name = query.split(" ", 1)[1]
        if name == "坏点":
            raise RuntimeError("timeout")
        return [_result(f"{name}攻略", f"https://example.com/{name}", name)]

    monkeypatch.setattr(research, "web_search", fake_search)
    spots = [{"name": "好点1", "aliases": []}, {"name": "坏点", "aliases": []},
             {"name": "好点2", "aliases": []}]
    evidence, by_name = research.collect_spot_evidence("杭州", spots, workers=3)
    assert [e["title"] for e in evidence] == ["好点1攻略", "好点2攻略"]
    assert "坏点" not in by_name
