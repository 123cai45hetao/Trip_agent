"""Open-Meteo 每日天气预报（免 key）。

返回每天：天气文字、最高/最低气温、降水概率、日出、日落。
"""
import json
import urllib.parse
import urllib.request
from datetime import date, timedelta

WMO_TEXT = {
    0: "晴", 1: "晴间多云", 2: "多云", 3: "阴",
    45: "雾", 48: "雾凇",
    51: "小毛毛雨", 53: "毛毛雨", 55: "大毛毛雨",
    61: "小雨", 63: "中雨", 65: "大雨", 66: "冻雨", 67: "强冻雨",
    71: "小雪", 73: "中雪", 75: "大雪", 77: "雪粒",
    80: "阵雨", 81: "中阵雨", 82: "强阵雨", 85: "阵雪", 86: "强阵雪",
    95: "雷阵雨", 96: "雷阵雨伴冰雹", 99: "强雷阵雨伴冰雹",
}


def fetch_daily_forecast(lat: float, lng: float, start_date: str, days: int, timeout: int = 20) -> dict:
    """查从 start_date 起 days 天的每日天气，返回 {日期: {...}}。

    每条字段：date / weather_code / text / temp_min / temp_max / rain_prob / sunrise / sunset。
    失败抛 RuntimeError，由调用方决定降级策略。
    """
    start = date.fromisoformat(start_date)
    end = (start + timedelta(days=max(1, days) - 1)).isoformat()
    params = {
        "latitude": lat,
        "longitude": lng,
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset",
        "timezone": "Asia/Shanghai",
        "start_date": start_date,
        "end_date": end,
    }
    url = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception as e:
        raise RuntimeError(f"Open-Meteo 天气请求失败: {e!r}")

    daily = data.get("daily") or {}
    times = daily.get("time") or []
    out = {}
    for i, d in enumerate(times):
        code = (daily.get("weather_code") or [None] * len(times))[i]
        sunrise = (daily.get("sunrise") or [None] * len(times))[i]
        sunset = (daily.get("sunset") or [None] * len(times))[i]
        out[d] = {
            "date": d,
            "weather_code": code,
            "text": WMO_TEXT.get(code, "未知天气"),
            "temp_min": (daily.get("temperature_2m_min") or [None] * len(times))[i],
            "temp_max": (daily.get("temperature_2m_max") or [None] * len(times))[i],
            "rain_prob": (daily.get("precipitation_probability_max") or [None] * len(times))[i],
            "sunrise": sunrise[11:16] if isinstance(sunrise, str) else None,
            "sunset": sunset[11:16] if isinstance(sunset, str) else None,
        }
    return out
