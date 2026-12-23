"""只接受正数的环境变量配置。"""

import os
from typing import TypeVar

_Number = TypeVar("_Number", int, float)


def _positive_number(name: str, default: _Number, parse: type[_Number]) -> _Number:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = parse(raw.strip())
    except ValueError:
        return default
    return value if value > 0 else default


def get_env_int(name: str, default: int) -> int:
    return _positive_number(name, default, int)


def get_env_float(name: str, default: float) -> float:
    return _positive_number(name, default, float)
