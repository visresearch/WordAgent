"""会话和消息标识符。"""

import re
import secrets
import time
import uuid
from typing import Any


def generate_uuid7() -> str:
    """生成按时间排序的 UUIDv7 字符串，不引入额外运行时依赖。"""
    timestamp_ms = (time.time_ns() // 1_000_000) & ((1 << 48) - 1)
    value = (timestamp_ms << 80) | (0x7 << 76) | (secrets.randbits(12) << 64) | (0b10 << 62) | secrets.randbits(62)
    return str(uuid.UUID(int=value))


def normalize_uuid(value: Any) -> str | None:
    """把 UUID 输入规范化为小写连字符格式；非法值返回 None。"""
    if value is None:
        return None
    try:
        return str(uuid.UUID(str(value).strip()))
    except (AttributeError, TypeError, ValueError):
        return None


def parse_int_like(value: object) -> int | None:
    """解析整数或带正负号的十进制字符串，拒绝布尔值和浮点数。"""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and re.fullmatch(r"[+-]?\d+", value.strip()):
        try:
            return int(value)
        except ValueError:
            return None
    return None
