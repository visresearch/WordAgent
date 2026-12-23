"""在工具 schema 校验前处理模型输出的参数形态。"""

from typing import Any

from app.core.logging import get_logger
from app.services.utils.json_repair import parse_tool_args_with_repair

logger = get_logger(__name__)


_STYLE_DEFAULTS = {
    "pS_": ["left", 0, 0, 0, 0, 0, 0, "", 1],
    "rS_": ["", 12, False, False, 0, "#000000", "#000000", 0, False, False, False],
    "cS_": [1, 1, "left", "center"],
    "tS_": [1],
}


def _pad_style_array(style_id: str, style_value: Any) -> Any:
    """Pad known style arrays when the model omits trailing default fields."""
    if not isinstance(style_value, list):
        return style_value

    for prefix, defaults in _STYLE_DEFAULTS.items():
        if not style_id.startswith(prefix):
            continue
        if len(style_value) >= len(defaults):
            return style_value
        return [*style_value, *defaults[len(style_value) :]]

    return style_value


def _normalize_style_shapes(document: dict) -> dict:
    """Normalize generate_document styles before Pydantic validates them."""
    styles = document.get("styles")
    if not isinstance(styles, dict):
        return document

    normalized_styles = {style_id: _pad_style_array(style_id, style_value) for style_id, style_value in styles.items()}
    return {**document, "styles": normalized_styles}


def normalize_tool_args(tool_name: str, raw_args: Any) -> dict:
    """只为 generate_document 解析嵌套 JSON 并补足样式默认值。"""
    args = parse_tool_args_with_repair(raw_args)
    if args is None:
        raise ValueError("工具参数不是合法 JSON 对象")
    if tool_name != "generate_document":
        return args

    document = args.get("document")
    if isinstance(document, str):
        document = parse_tool_args_with_repair(document)
        if document is None:
            logger.warning("document 字符串解析失败，将由 schema 处理")
    if isinstance(document, dict):
        return {**args, "document": _normalize_style_shapes(document)}
    return args
