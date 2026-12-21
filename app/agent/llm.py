"""模型调用封装：统一读取环境变量、请求智谱模型、解析 JSON 返回。"""
from __future__ import annotations

import json
import os
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

client = OpenAI(
    api_key=os.environ["ZHIPU_API_KEY"],
    base_url=os.environ.get("ZHIPU_BASE_URL", "https://open.bigmodel.cn/api/paas/v4/"),
    timeout=120,
    max_retries=1,
)


class LLMJSONError(ValueError):
    """模型返回不是可解析的 JSON。"""


def _strip_fence(t: str) -> str:
    if t.startswith("```"):
        first_nl = t.find("\n")
        t = t[first_nl + 1:].strip() if first_nl != -1 else ""
    if t.endswith("```"):
        t = t[:-3].strip()
    return t


def _salvage_objects(t: str, key: str) -> list | None:
    """从被截断的 JSON 文本里，按 key 对应的数组尽量取出完整的对象。"""
    idx = t.find(f'"{key}"')
    if idx == -1:
        return None
    lb = t.find("[", idx)
    if lb == -1:
        return None
    dec = json.JSONDecoder()
    pos, n = lb + 1, len(t)
    items = []
    while pos < n:
        while pos < n and t[pos] in " \t\r\n,":
            pos += 1
        if pos >= n or t[pos] == "]":
            break
        if t[pos] != "{":
            break
        try:
            obj, end = dec.raw_decode(t, pos)
        except Exception:
            break
        items.append(obj)
        pos = end
    return items


def load_llm_json(raw: str) -> dict:
    """解析模型返回的 JSON：容忍代码块围栏、尾随文字，以及数组被截断时保留已完整部分。"""
    t = _strip_fence((raw or "").lstrip("\ufeff").strip())
    try:
        obj, _ = json.JSONDecoder().raw_decode(t)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    for key in ("items", "picks"):
        items = _salvage_objects(t, key)
        if items is not None:
            out = {key: items}
            if key == "picks":
                out["summary"] = ""
            return out
    raise LLMJSONError(f"模型返回无法解析为 JSON：{(raw or '')[:120]!r}")


def chat_json(prompt: str, *, max_tokens: int = 1500, temperature: float = 0.1) -> dict:
    """发一段提示词给模型，返回解析后的 JSON 对象。"""
    resp = client.chat.completions.create(
        model=os.environ["ZHIPU_MODEL"],
        messages=[{"role": "user", "content": prompt}],
        temperature=temperature,
        max_tokens=max_tokens,
    )
    raw = (resp.choices[0].message.content or "").strip()
    return load_llm_json(raw)
