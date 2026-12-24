import io
import json
import urllib.error
import urllib.request
from urllib.parse import parse_qs, urlparse

import pytest

from app.providers import bocha_search, tencent_map, weather


class FakeResponse:
    def __init__(self, payload):
        self._raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _patch_urlopen(monkeypatch, payload=None, error=None, recorder=None):
    def fake_urlopen(url_or_req, timeout=None):
        if recorder is not None:
            recorder.append((url_or_req, timeout))
        if error is not None:
            raise error
        return FakeResponse(payload)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)


# ---------- 腾讯地点搜索 ----------

def test_tencent_search_poi_maps_fields_and_params(monkeypatch):
    payload = {
        "status": 0,
        "message": "query ok",
        "count": 1,
        "data": [{
            "id": "pid_1",
            "title": " 莲花山公园 ",
            "address": "福田区红荔路",
            "category": "旅游景点:公园",
            "location": {"lat": 22.55, "lng": 114.06},
            "ad_info": {"district": "福田区"},
        }],
    }
    calls = []
    _patch_urlopen(monkeypatch, payload=payload, recorder=calls)

    result = tencent_map.search_poi("深圳", "景点", limit=7)

    assert result == [{
        "poi_id": "pid_1",
        "name": "莲花山公园",
        "address": "福田区红荔路",
        "category": "旅游景点:公园",
        "district": "福田区",
        "lat": 22.55,
        "lng": 114.06,
    }]
    url = calls[0][0]
    qs = parse_qs(urlparse(url).query)
    assert qs["keyword"] == ["景点"]
    assert qs["boundary"] == ["region(深圳,0)"]
    assert qs["page_size"] == ["7"]
    assert qs["key"] == ["test-tencent-key"]
    assert calls[0][1] == 15


def test_tencent_search_poi_requires_key(monkeypatch):
    monkeypatch.delenv("TENCENT_MAP_KEY", raising=False)
    with pytest.raises(RuntimeError, match="TENCENT_MAP_KEY"):
        tencent_map.search_poi("深圳", "景点")


def test_tencent_search_poi_status_error(monkeypatch):
    _patch_urlopen(monkeypatch, payload={"status": 311, "message": "key格式错误"})
    with pytest.raises(RuntimeError, match="status=311"):
        tencent_map.search_poi("深圳", "景点")


def test_tencent_search_poi_http_error(monkeypatch):
    err = urllib.error.HTTPError("http://x", 500, "Server Error", None, io.BytesIO(b"boom"))
    _patch_urlopen(monkeypatch, error=err)
    with pytest.raises(RuntimeError, match="HTTP 500"):
        tencent_map.search_poi("深圳", "景点")


def test_tencent_search_poi_network_error(monkeypatch):
    _patch_urlopen(monkeypatch, error=TimeoutError("timed out"))
    with pytest.raises(RuntimeError, match="请求失败"):
        tencent_map.search_poi("深圳", "景点")


# ---------- 博查网页搜索 ----------

def test_bocha_web_search_maps_fields_and_request(monkeypatch):
    payload = {"code": 200, "data": {"webPages": {"value": [{
        "id": "ref_1",
        "name": " 深圳周末 ",
        "url": "https://example.com/a",
        "snippet": "短摘要",
        "summary": "长摘要内容",
        "siteName": "网易",
        "datePublished": "2026-12-10T00:00:00+08:00",
    }]}}}
    calls = []
    _patch_urlopen(monkeypatch, payload=payload, recorder=calls)

    result = bocha_search.web_search("深圳周末去哪", count=3)

    assert result == [{
        "title": "深圳周末",
        "url": "https://example.com/a",
        "snippet": "长摘要内容",
        "media": "网易",
        "publish_date": "2026-12-10",
        "refer": "ref_1",
    }]
    req, timeout = calls[0]
    assert isinstance(req, urllib.request.Request)
    assert req.full_url == bocha_search.BOCHA_ENDPOINT
    assert "bocha" in req.full_url and req.full_url.endswith("/v1/web-search")
    assert timeout == 12
    assert json.loads(req.data.decode("utf-8")) == {
        "query": "深圳周末去哪", "freshness": "noLimit", "summary": True, "count": 3,
    }
    headers = {k.lower(): v for k, v in req.header_items()}
    assert headers["authorization"] == "Bearer test-key"


def test_bocha_web_search_empty_and_missing_key(monkeypatch):
    _patch_urlopen(monkeypatch, payload={"code": 200, "data": {"webPages": {"value": []}}})
    assert bocha_search.web_search("无结果") == []

    monkeypatch.delenv("BOCHA_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="BOCHA_API_KEY"):
        bocha_search.web_search("深圳")


def test_bocha_web_search_http_error(monkeypatch):
    err = urllib.error.HTTPError("http://x", 401, "Unauthorized", None, io.BytesIO(b"denied"))
    _patch_urlopen(monkeypatch, error=err)
    with pytest.raises(RuntimeError, match="HTTP 401"):
        bocha_search.web_search("深圳")


# ---------- Open-Meteo 天气 ----------

def _weather_payload(codes=(51, 3)):
    return {
        "daily": {
            "time": ["2026-12-19", "2026-12-20"],
            "weather_code": list(codes),
            "temperature_2m_max": [17.8, 14.2],
            "temperature_2m_min": [10.7, 6.9],
            "precipitation_probability_max": [78, 20],
            "sunrise": ["2026-12-19T06:58", "2026-12-20T06:59"],
            "sunset": ["2026-12-19T17:43", "2026-12-20T17:43"],
        }
    }


def test_weather_forecast_maps_days_and_params(monkeypatch):
    calls = []
    _patch_urlopen(monkeypatch, payload=_weather_payload(), recorder=calls)

    out = weather.fetch_daily_forecast(22.54, 114.05, "2026-12-19", 2)

    assert out["2026-12-19"] == {
        "date": "2026-12-19",
        "weather_code": 51,
        "text": "小毛毛雨",
        "temp_min": 10.7,
        "temp_max": 17.8,
        "rain_prob": 78,
        "sunrise": "06:58",
        "sunset": "17:43",
    }
    assert out["2026-12-20"]["text"] == "阴"
    assert out["2026-12-20"]["sunset"] == "17:43"

    url = calls[0][0]
    qs = parse_qs(urlparse(url).query)
    assert qs["latitude"] == ["22.54"]
    assert qs["longitude"] == ["114.05"]
    assert qs["timezone"] == ["Asia/Shanghai"]
    assert qs["start_date"] == ["2026-12-19"]
    assert qs["end_date"] == ["2026-12-20"]


def test_weather_forecast_single_day_end_date_and_unknown_code(monkeypatch):
    _patch_urlopen(monkeypatch, payload=_weather_payload(codes=(123, 0)))
    out = weather.fetch_daily_forecast(22.54, 114.05, "2026-12-19", 1)
    assert set(out) == {"2026-12-19", "2026-12-20"}
    assert out["2026-12-19"]["text"] == "未知天气"


def test_weather_forecast_failure_raises(monkeypatch):
    _patch_urlopen(monkeypatch, error=RuntimeError("network down"))
    with pytest.raises(RuntimeError, match="Open-Meteo"):
        weather.fetch_daily_forecast(22.54, 114.05, "2026-12-19", 2)


# ---------- 腾讯路线规划 ----------

def _route_payload(routes):
    return {"status": 0, "message": "query ok", "result": {"routes": routes}}


def test_tencent_fetch_route_transit_prefers_subway(monkeypatch):
    payload = _route_payload([
        {"distance": 8000, "duration": 50, "steps": [
            {"mode": "TRANSIT", "lines": [{"vehicle": "BUS", "title": "公交 123"}]}]},
        {"distance": 9000, "duration": 40, "steps": [
            {"mode": "TRANSIT", "lines": [{"vehicle": "SUBWAY", "title": "地铁 2 号线"}]}]},
    ])
    calls = []
    _patch_urlopen(monkeypatch, payload=payload, recorder=calls)

    leg = tencent_map.fetch_route("transit", {"lat": 22.54, "lng": 114.05}, {"lat": 22.55, "lng": 114.06})

    assert leg == {"mode": "transit", "distance_km": 9.0, "duration_min": 40, "source": "tencent"}
    url = calls[0][0]
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    assert parsed.path == "/ws/direction/v1/transit/"
    assert qs["from"] == ["22.54,114.05"]
    assert qs["to"] == ["22.55,114.06"]
    assert qs["key"] == ["test-tencent-key"]


def test_tencent_fetch_route_walking_and_status_error(monkeypatch):
    _patch_urlopen(monkeypatch, payload=_route_payload([
        {"distance": 1200, "duration": 18}]))
    leg = tencent_map.fetch_route("walk", {"lat": 22.54, "lng": 114.05}, {"lat": 22.55, "lng": 114.06})
    assert leg["distance_km"] == 1.2 and leg["duration_min"] == 18

    _patch_urlopen(monkeypatch, payload={"status": 121, "message": "此key每日调用量已达到上限"})
    with pytest.raises(RuntimeError, match="status=121"):
        tencent_map.fetch_route("walk", {"lat": 22.54, "lng": 114.05}, {"lat": 22.55, "lng": 114.06})


def test_tencent_decode_polyline_uses_relative_deltas_and_ignores_leading_separator():
    # 第一对是绝对坐标，其余是相对前一点的百万分之一度差值。
    decoded = tencent_map.decode_polyline(";22.54,114.05;500,1200;600,-400;")

    assert decoded == [
        (22.54, 114.05),
        (22.5405, 114.0512),
        (22.5411, 114.0508),
    ]


def test_tencent_decode_polyline_accepts_current_numeric_array():
    # direction/v1 实际返回扁平数组：首对是十进制度，后续才是百万分之一度的差值。
    decoded = tencent_map.decode_polyline([22.482912, 113.948681, 132, -244, -10, 60])

    assert decoded == [
        (22.482912, 113.948681),
        (22.483044, 113.948437),
        (22.483034, 113.948497),
    ]


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "22540000,114050000",
        "bad",
        "22540000,114050000;oops,1",
        [],
        [22.54, 114.05],
        [22.54, 114.05, 100],
        [22.54, 114.05, "oops", 1],
        [22.54, 114.05, float("nan"), 0],
        [100, 114.05, 0, 0],
    ],
)
def test_tencent_decode_polyline_rejects_broken_input(raw):
    with pytest.raises((TypeError, ValueError)):
        tencent_map.decode_polyline(raw)


def test_tencent_fetch_route_geometry_joins_walk_and_subway_segments_in_order(monkeypatch):
    payload = _route_payload([
        {"distance": 500, "duration": 7, "polyline": "22.54,114.05;1000,0", "steps": []},
        {
            "distance": 2800,
            "duration": 16,
            "steps": [
                {"mode": "WALKING", "polyline": "22.54,114.05;1000,0"},
                {
                    "mode": "TRANSIT",
                    "lines": [{
                        "vehicle": "SUBWAY",
                        "title": "地铁 2 号线",
                        "polyline": "22.541,114.05;0,1000",
                    }],
                },
                {"mode": "WALKING", "polyline": "22.541,114.051;0,500"},
            ],
        },
    ])
    calls = []
    _patch_urlopen(monkeypatch, payload=payload, recorder=calls)

    leg = tencent_map.fetch_route_geometry(
        "transit", {"lat": 22.54, "lng": 114.05}, {"lat": 22.541, "lng": 114.0515}
    )

    assert leg["mode"] == "transit" and leg["duration_min"] == 16 and leg["distance_km"] == 2.8
    assert leg["polyline"] == [
        [22.54, 114.05],
        [22.541, 114.05],
        [22.541, 114.051],
        [22.541, 114.0515],
    ]
    assert leg["source"] == "tencent" and len(calls) == 1


def test_tencent_fetch_route_geometry_falls_back_to_route_polyline_and_rejects_missing(monkeypatch):
    _patch_urlopen(monkeypatch, payload=_route_payload([
        {"distance": 900, "duration": 12, "polyline": "22.54,114.05;300,400", "steps": []},
    ]))
    leg = tencent_map.fetch_route_geometry(
        "walk", {"lat": 22.54, "lng": 114.05}, {"lat": 22.5403, "lng": 114.0504}
    )
    assert leg["polyline"] == [[22.54, 114.05], [22.5403, 114.0504]]
    assert leg["mode"] == "walk"

    _patch_urlopen(monkeypatch, payload=_route_payload([
        {"distance": 900, "duration": 12, "steps": []},
    ]))
    with pytest.raises(RuntimeError, match="未返回可用折线"):
        tencent_map.fetch_route_geometry(
            "walk", {"lat": 22.54, "lng": 114.05}, {"lat": 22.5403, "lng": 114.0504}
        )


def test_tencent_fetch_route_geometry_joins_real_numeric_array_segments(monkeypatch):
    payload = _route_payload([
        {
            "distance": 3200,
            "duration": 18,
            "steps": [
                {"mode": "WALKING", "polyline": [22.54, 114.05, 1000, 0]},
                {
                    "mode": "TRANSIT",
                    "lines": [{
                        "vehicle": "SUBWAY",
                        "title": "地铁 2 号线",
                        "polyline": [22.541, 114.05, 0, 1000],
                    }],
                },
                {"mode": "WALKING", "polyline": [22.541, 114.051, 0, 500]},
            ],
        },
    ])
    _patch_urlopen(monkeypatch, payload=payload)

    leg = tencent_map.fetch_route_geometry(
        "transit", {"lat": 22.54, "lng": 114.05}, {"lat": 22.541, "lng": 114.0515}
    )

    assert leg["polyline"] == [
        [22.54, 114.05],
        [22.541, 114.05],
        [22.541, 114.051],
        [22.541, 114.0515],
    ]
    assert leg["distance_km"] == 3.2 and leg["duration_min"] == 18


def test_tencent_search_poi_quota_error_exposes_kind(monkeypatch):
    _patch_urlopen(monkeypatch, payload={"status": 121, "message": "此key每日调用量已达到上限"})
    with pytest.raises(tencent_map.TencentMapError) as ei:
        tencent_map.search_poi("深圳", "世界之窗")
    assert ei.value.kind == "quota" and ei.value.status == 121
    assert "status=121" in str(ei.value)


def test_tencent_search_poi_rate_limit_and_network_kinds(monkeypatch):
    _patch_urlopen(monkeypatch, payload={"status": 120, "message": "此key每秒请求量已达到上限"})
    with pytest.raises(tencent_map.TencentMapError) as ei:
        tencent_map.search_poi("深圳", "景点")
    assert ei.value.kind == "rate_limit"

    _patch_urlopen(monkeypatch, error=TimeoutError("timed out"))
    with pytest.raises(tencent_map.TencentMapError) as ei2:
        tencent_map.search_poi("深圳", "景点")
    assert ei2.value.kind == "network"
