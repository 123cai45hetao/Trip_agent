"""提示词加载：唯一维护来源是 docs/prompts.md。"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROMPTS_MD = ROOT / "docs" / "prompts.md"

REQUIRED_PROMPTS = (
    "PARSE_PROMPT",
    "EXTRACT_CANDIDATES_PROMPT",
    "EXTRACT_LODGINGS_PROMPT",
    "SELECT_PROMPT",
    "COMPOSE_PROMPT",
)


def _load_prompts() -> dict[str, str]:
    text = PROMPTS_MD.read_text(encoding="utf-8")
    found: dict[str, str] = {}
    for m in re.finditer(r"^## [0-9a-z]+\. `([A-Z_]+)`.*?```text\n(.*?)\n```", text, re.S | re.M):
        found[m.group(1)] = m.group(2)
    missing = [name for name in REQUIRED_PROMPTS if name not in found]
    assert not missing, f"docs/prompts.md 缺少提示词：{missing}"
    return found


PROMPTS = _load_prompts()


def get_prompt(name: str) -> str:
    """按名字取提示词模板。"""
    if name not in PROMPTS:
        raise KeyError(f"未找到提示词：{name}")
    return PROMPTS[name]
