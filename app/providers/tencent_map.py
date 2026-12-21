"""腾讯位置服务：地点搜索与路线规划。

地点搜索返回基础地理字段：poi_id / name / address / category / district / lat / lng。
路线规划返回两点间真实路线距离（公里）与耗时（分钟）。
开放时间、门票、预约等信息不在此接口返回，由网页搜索证据提供。
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


def search_poi(city: str, keyword: str, limit: int = 5, timeout: int = 15) -> list[dict]:
    """按城市 + 关键词搜地点，返回统一字段的列表。

    每项字段：poi_id / name / address / category / district / lat / lng。
    无结果或失败抛 RuntimeError，不返回半截数据。
    """
    key = os.environ.get("TENCENT_MAP_KEY", "").strip()
    if not key:
        raise RuntimeError("缺少 TENCENT_MAP_KEY，请在 .env 中配置")

    params = {
        "keyword": keyword,
        "boundary": f"region({city},0)",
        "page_size": str(limit),
        "page_index": "1",
        "key": key,
    }
    url = "https://apis.map.qq.com/ws/place/v1/search?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"腾讯地点搜索 HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:200]}")
    except Exception as e:
        raise RuntimeError(f"腾讯地点搜索请求失败: {e!r}")

    if data.get("status") != 0:
        raise RuntimeError(f"腾讯地点搜索失败: status={data.get('status')} {data.get('message')}")

    pois = []
    for it in data.get("data") or []:
        loc = it.get("location") or {}
        ad = it.get("ad_info") or {}
        pois.append({
            "poi_id": str(it.get("id") or ""),
            "name": (it.get("title") or "").strip(),
            "address": (it.get("address") or "").strip(),
            "category": (it.get("category") or "").strip(),
            "district": (ad.get("district") or "").strip(),
            "lat": loc.get("lat"),
            "lng": loc.get("lng"),
        })
    return pois


ROUTE_PATHS = {
    "transit": "transit",
    "walk": "walking",
    "drive": "driving",
    "bicycling": "bicycling",
}


def _pick_transit_route(routes: list[dict]) -> dict:
    """公交方案里优先选含地铁的那条，没有就取第一条。"""
    def has_subway(route: dict) -> bool:
        for step in route.get("steps") or []:
            if step.get("mode") != "TRANSIT":
                continue
            lines = step.get("lines") or []
            if not lines:
                continue
            line = lines[0] or {}
            vehicle = str(line.get("vehicle") or "").upper()
            title = str(line.get("title") or "")
            if vehicle == "SUBWAY" or "地铁" in title or "轨道" in title:
                return True
        return False

    for r in routes:
        if has_subway(r):
            return r
    return routes[0]


def fetch_route(mode: str, from_point: dict, to_point: dict, timeout: int = 15) -> dict:
    """调腾讯路线规划接口（direction/v1）拿两点间真实距离与耗时。

    mode 支持 transit（公交地铁）/ walk（步行）/ drive（驾车）/ bicycling（骑行）。
    返回 {mode, distance_km, duration_min, source}；失败抛 RuntimeError。
    """
    key = os.environ.get("TENCENT_MAP_KEY", "").strip()
    if not key:
        raise RuntimeError("缺少 TENCENT_MAP_KEY，请在 .env 中配置")
    path = ROUTE_PATHS.get(mode)
    if not path:
        raise ValueError(f"不支持的路线方式: {mode}")

    params = {
        "from": f"{from_point['lat']},{from_point['lng']}",
        "to": f"{to_point['lat']},{to_point['lng']}",
        "key": key,
        "output": "json",
    }
    url = f"https://apis.map.qq.com/ws/direction/v1/{path}/?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"腾讯路线规划 HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:200]}")
    except Exception as e:
        raise RuntimeError(f"腾讯路线规划请求失败: {e!r}")

    if data.get("status") != 0:
        raise RuntimeError(f"腾讯路线规划失败: status={data.get('status')} {data.get('message')}")

    routes = (data.get("result") or {}).get("routes") or []
    if not routes:
        raise RuntimeError("腾讯路线规划无可用方案")
    route = _pick_transit_route(routes) if mode == "transit" else routes[0]

    distance_m = float(route.get("distance") or 0)
    duration_min = float(route.get("duration") or 0)
    return {
        "mode": mode,
        "distance_km": round(distance_m / 1000.0, 1),
        "duration_min": max(1, int(round(duration_min))),
        "source": "tencent",
    }
