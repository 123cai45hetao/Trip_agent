"""腾讯位置服务：地点搜索与路线规划。

地点搜索返回基础地理字段：poi_id / name / address / category / district / lat / lng。
路线规划返回两点间真实路线距离（公里）与耗时（分钟）。
开放时间、门票、预约等信息不在此接口返回，由网页搜索证据提供。
"""
import json
import math
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

# 腾讯地图返回的常见错误码分组：121=当天调用量上限，120=每秒请求上限，其余为 key/权限/配置问题
_CONFIG_STATUSES = frozenset({110, 111, 112, 113, 122, 123, 199, 311})


class TencentMapError(RuntimeError):
    """腾讯地图接口错误：message 保持原格式，kind 供上层区分额度 / 限频 / 配置 / 网络等问题。"""

    def __init__(self, message: str, *, kind: str = "api", status: int | None = None):
        super().__init__(message)
        self.kind = kind
        self.status = status


def _status_kind(status: int) -> str:
    if status == 121:
        return "quota"          # 此key每日调用量已达到上限
    if status == 120:
        return "rate_limit"     # 此key每秒请求量已达到上限
    if status in _CONFIG_STATUSES:
        return "config"
    return "api"


def search_poi(city: str, keyword: str, limit: int = 5, timeout: int = 15) -> list[dict]:
    """按城市 + 关键词搜地点，返回统一字段的列表。

    每项字段：poi_id / name / address / category / district / lat / lng。
    无结果或失败抛 TencentMapError（RuntimeError 子类），不返回半截数据。
    """
    key = os.environ.get("TENCENT_MAP_KEY", "").strip()
    if not key:
        raise TencentMapError("缺少 TENCENT_MAP_KEY，请在 .env 中配置", kind="config")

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
        kind = "rate_limit" if e.code == 429 else "http"
        raise TencentMapError(f"腾讯地点搜索 HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:200]}",
                              kind=kind, status=e.code)
    except Exception as e:
        raise TencentMapError(f"腾讯地点搜索请求失败: {e!r}", kind="network")

    status = data.get("status")
    if status != 0:
        raise TencentMapError(
            f"腾讯地点搜索失败: status={status} {data.get('message')}",
            kind=_status_kind(status if isinstance(status, int) else -1), status=status,
        )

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


def _fetch_route_plan(mode: str, from_point: dict, to_point: dict, timeout: int) -> dict:
    """请求腾讯路线规划并返回选中的那条方案（不含字段裁剪）。"""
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
    return _pick_transit_route(routes) if mode == "transit" else routes[0]


def _route_summary(mode: str, route: dict) -> dict:
    """把腾讯方案的米/秒级字段统一成产品使用的公里/分钟。"""

    distance_m = float(route.get("distance") or 0)
    duration_min = float(route.get("duration") or 0)
    return {
        "mode": mode,
        "distance_km": round(distance_m / 1000.0, 1),
        "duration_min": max(1, int(round(duration_min))),
        "source": "tencent",
    }


def fetch_route(mode: str, from_point: dict, to_point: dict, timeout: int = 6) -> dict:
    """调腾讯路线规划接口（direction/v1）拿两点间真实距离与耗时。

    mode 支持 transit（公交地铁）/ walk（步行）/ drive（驾车）/ bicycling（骑行）。
    返回 {mode, distance_km, duration_min, source}；失败抛 RuntimeError。
    默认 6s 超时（矩阵最多重试 1 次，避免单点慢查询拖垮整次排程）。
    """
    return _route_summary(mode, _fetch_route_plan(mode, from_point, to_point, timeout))


def decode_polyline(polyline: object) -> list[tuple[float, float]]:
    """解码腾讯路线的压缩折线。

    腾讯路线接口会返回两种形状：旧版的分号字符串，以及当前
    direction/v1 使用的扁平数值数组。两者规则相同：前两个元素是绝对
    lat/lng，之后每两个元素是相对前一点的差值（单位 1e-6 度）。
    坐标是 GCJ-02，保持 lat/lng 顺序。
    """
    if isinstance(polyline, str):
        if not polyline.strip():
            raise ValueError("腾讯折线为空")
        values: list[object] = []
        for item in polyline.strip().split(";"):
            if not item.strip():
                continue
            parts = item.split(",")
            if len(parts) != 2:
                raise ValueError("腾讯折线片段格式错误")
            values.extend(parts)
    elif isinstance(polyline, (list, tuple)):
        if not polyline:
            raise ValueError("腾讯折线为空")
        values = list(polyline)
    else:
        raise TypeError("腾讯折线必须是字符串或数值数组")

    if len(values) < 4 or len(values) % 2:
        raise ValueError("腾讯折线至少需要两个完整坐标点")

    numbers: list[float] = []
    for value in values:
        if isinstance(value, bool):
            raise TypeError("腾讯折线包含非数字值")
        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("腾讯折线包含非数字值") from exc
        if not math.isfinite(number):
            raise ValueError("腾讯折线包含非有限数值")
        numbers.append(number)

    points: list[tuple[float, float]] = []
    for index in range(0, len(numbers), 2):
        if not points:
            lat, lng = numbers[index], numbers[index + 1]
        else:
            lat = points[-1][0] + numbers[index] / 1_000_000.0
            lng = points[-1][1] + numbers[index + 1] / 1_000_000.0
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
            raise ValueError("腾讯折线坐标越界")
        points.append((round(lat, 6), round(lng, 6)))

    return points


def _append_polyline(points: list[tuple[float, float]], raw: object) -> None:
    """拼接一段折线，跳过坏片段，并去掉换乘点重复的坐标。"""
    try:
        segment = decode_polyline(raw)
    except (TypeError, ValueError):
        return
    if points and points[-1] == segment[0]:
        segment = segment[1:]
    points.extend(segment)


def route_polyline(route: dict, mode: str) -> list[tuple[float, float]]:
    """从已选中的腾讯方案中按行进顺序提取完整折线。

    步行/骑行/驾车优先取路线级 polyline。公交方案由各步行段和所乘线路的
    polyline 依次拼成；有的响应只给路线级折线，因此最后再回退到它。
    """
    points: list[tuple[float, float]] = []
    if mode == "transit":
        for step in route.get("steps") or []:
            if not isinstance(step, dict):
                continue
            if step.get("mode") == "TRANSIT":
                lines = step.get("lines") or []
                raw = (lines[0] or {}).get("polyline") if lines and isinstance(lines[0], dict) else None
                _append_polyline(points, raw or step.get("polyline"))
            else:
                _append_polyline(points, step.get("polyline"))
        if len(points) < 2:
            _append_polyline(points, route.get("polyline"))
    else:
        _append_polyline(points, route.get("polyline"))
        if len(points) < 2:
            for step in route.get("steps") or []:
                if isinstance(step, dict):
                    _append_polyline(points, step.get("polyline"))

    if len(points) < 2:
        raise RuntimeError("腾讯路线规划未返回可用折线")
    return points


def fetch_route_geometry(mode: str, from_point: dict, to_point: dict, timeout: int = 15) -> dict:
    """取实际路线的同时返回完整折线，供最终行程地图绘制。

    在 ``fetch_route`` 的返回字段上增加 ``polyline``（[[lat, lng], ...]）。
    没有可用折线时抛 RuntimeError，由调用方明确降级，不能用直线冒充路线。
    """
    route = _fetch_route_plan(mode, from_point, to_point, timeout)
    summary = _route_summary(mode, route)
    polyline = route_polyline(route, mode)
    return {**summary, "polyline": [[lat, lng] for lat, lng in polyline]}
