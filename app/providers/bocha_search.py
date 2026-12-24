"""博查网页搜索客户端。

返回字段：title / url / snippet / media / publish_date / refer。
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

BOCHA_ENDPOINT = os.environ.get("BOCHA_BASE_URL") or "https://api.bocha.cn/v1/web-search"


def _parse_results(data: dict) -> list[dict]:
    """把博查返回的 webPages.value 统一成内部字段；结构缺失时返回空列表。"""
    pages = ((data.get("data") or {}).get("webPages") or {}).get("value") or []
    results = []
    for it in pages:
        pub = str(it.get("datePublished") or it.get("dateLastCrawled") or "").strip()
        if len(pub) >= 10 and pub[4] == "-" and pub[7] == "-":
            pub = pub[:10]
        results.append({
            "title": str(it.get("name") or "").strip(),
            "url": str(it.get("url") or "").strip(),
            "snippet": str(it.get("summary") or it.get("snippet") or "").strip(),
            "media": str(it.get("siteName") or "").strip(),
            "publish_date": pub,
            "refer": str(it.get("id") or "").strip(),
        })
    return results


SEARCH_TIMEOUT_SEC = 12


def web_search(query: str, count: int = 5, timeout: int = SEARCH_TIMEOUT_SEC) -> list[dict]:
    """调博查 Web Search API 搜网页。

    每项字段：title / url / snippet / media / publish_date / refer。
    无结果返回 []；请求失败抛 RuntimeError；单次超时默认 12s（配合总检索预算）。
    """
    key = os.environ.get("BOCHA_API_KEY", "").strip()
    if not key:
        raise RuntimeError("缺少 BOCHA_API_KEY，请在 .env 中配置")

    payload = {"query": query, "freshness": "noLimit", "summary": True, "count": count}
    req = urllib.request.Request(
        BOCHA_ENDPOINT,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"博查搜索 HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:200]}")
    except Exception as e:
        raise RuntimeError(f"博查搜索请求失败: {e!r}")

    code = data.get("code")
    if code not in (200, "200", None):
        raise RuntimeError(f"博查搜索返回错误 code={code}: {str(data.get('msg') or '')[:200]}")
    return _parse_results(data)
