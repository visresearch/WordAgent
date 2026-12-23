"""提示词文件和模型文本的通用处理。"""

from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=192)
def read_prompt(path: Path) -> str:
    """按完整路径缓存随应用发布的提示词。"""
    return path.read_text(encoding="utf-8").strip()


def strip_code_fence(text: str) -> str:
    """去掉可能包裹参数的 Markdown 代码块围栏。"""
    cleaned = text.strip()
    if cleaned.startswith("```") and cleaned.endswith("```"):
        lines = cleaned.splitlines()
        if len(lines) >= 2:
            return "\n".join(lines[1:-1]).strip()
    return cleaned
