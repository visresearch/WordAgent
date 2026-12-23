"""在工具日志与 MCP 事件中安全地序列化嵌套参数。"""

import json
from typing import Any


def to_jsonable(value: Any, *, expand: bool = False) -> Any:
    """日志会展开模型对象及 JSON 字符串，MCP 事件保持原始字符串。"""
    if expand and isinstance(value, str) and value.lstrip().startswith(("{", "[")):
        try:
            value = json.loads(value)
        except (ValueError, RecursionError):
            return value
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(k): to_jsonable(v, expand=expand) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_jsonable(item, expand=expand) for item in value]
    if expand and hasattr(value, "model_dump"):
        try:
            return to_jsonable(value.model_dump(), expand=True)
        except Exception:
            return str(value)
    return str(value)
