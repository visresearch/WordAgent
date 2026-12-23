"""解析模型输出的 JSON，保留字符串内容的原始标点。"""

import ast
import json
import re
from collections.abc import Iterator
from typing import Any

from .text import strip_code_fence


def repair_unescaped_quotes_in_json(raw: str) -> str:
    """修复 JSON 字符串值中的未转义双引号。"""
    out: list[str] = []
    in_string = False
    escape = False
    i = 0
    n = len(raw)

    while i < n:
        ch = raw[i]
        if in_string:
            if escape:
                out.append(ch)
                escape = False
                i += 1
                continue

            if ch == "\\":
                out.append(ch)
                escape = True
                i += 1
                continue

            if ch == '"':
                j = i + 1
                while j < n and raw[j] in " \t\r\n":
                    j += 1
                next_sig = raw[j] if j < n else ""
                if next_sig in {",", "}", "]", ":"}:
                    out.append('"')
                    in_string = False
                else:
                    out.append('\\"')
                i += 1
                continue

            out.append(ch)
            i += 1
            continue

        out.append(ch)
        if ch == '"':
            in_string = True
        i += 1

    return "".join(out)


def normalize_json_punctuation_outside_strings(raw: str) -> str:
    """Normalize common Chinese punctuation used as JSON separators.

    Only punctuation outside quoted strings is changed, so normal Chinese text
    inside values is preserved.
    """

    replacements = {
        "，": ",",
        "、": ",",
        "：": ":",
        "；": ";",
        "｛": "{",
        "｝": "}",
        "［": "[",
        "］": "]",
    }

    quote_pairs = {
        '"': '"',
        "'": "'",
        "“": "”",
        "‘": "’",
    }
    quote_output = {
        '"': '"',
        "'": "'",
        "“": '"',
        "”": '"',
        "‘": "'",
        "’": "'",
    }

    out: list[str] = []
    quote: str | None = None
    escape = False
    for ch in raw:
        if quote:
            if escape:
                out.append(ch)
                escape = False
            elif ch == "\\":
                out.append(ch)
                escape = True
            elif ch == quote:
                out.append(quote_output.get(ch, ch))
                quote = None
            else:
                out.append(ch)
            continue

        if ch in quote_pairs:
            quote = quote_pairs[ch]
            out.append(quote_output.get(ch, ch))
            continue

        out.append(replacements.get(ch, ch))

    return "".join(out)


def _loads_json_object_allow_trailing_closers(raw: str) -> dict | None:
    """Parse a JSON object and tolerate extra trailing closing delimiters.

    Some LLM tool calls end with one more `}`/`]` than needed. `json.loads`
    reports this as "Extra data" even though the first object is complete.
    Only accept this repair when the remaining text contains closing
    delimiters and whitespace only.
    """

    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        pass

    try:
        parsed, end = json.JSONDecoder().raw_decode(raw)
    except json.JSONDecodeError:
        return None

    if not isinstance(parsed, dict):
        return None

    remainder = raw[end:].strip()
    if remainder and all(ch in "]} \t\r\n" for ch in remainder):
        return parsed
    return None


def parse_tool_args_with_repair(raw_args: Any) -> dict | None:
    """尝试解析工具参数；若 JSON 非法，执行一次轻量修复后重试。"""
    if isinstance(raw_args, dict):
        return raw_args
    if not isinstance(raw_args, str) or not raw_args.strip():
        return None

    raw_args = strip_code_fence(raw_args)

    candidates = [raw_args]
    punctuation_repaired = normalize_json_punctuation_outside_strings(raw_args)
    if punctuation_repaired != raw_args:
        candidates.append(punctuation_repaired)

    for candidate in list(candidates):
        quote_repaired = repair_unescaped_quotes_in_json(candidate)
        if quote_repaired != candidate:
            candidates.append(quote_repaired)

    seen: set[str] = set()
    for candidate in candidates:
        if candidate in seen:
            continue
        seen.add(candidate)

        parsed = _loads_json_object_allow_trailing_closers(candidate)
        if parsed is not None:
            return parsed

        try:
            parsed = ast.literal_eval(candidate)
            return parsed if isinstance(parsed, dict) else None
        except (ValueError, SyntaxError, TypeError, RecursionError):
            continue

    return None


_QUOTE_TRANSLATION = str.maketrans({"“": '"', "”": '"', "「": '"', "」": '"', "‘": "'", "’": "'"})


def repaired_json_candidates(raw: str, *, partial: bool = False) -> Iterator[str]:
    """完整参数和流式片段共用修复顺序，流式结尾的逗号可能仍有后续内容。"""
    fixed = raw
    for _ in range(10 if partial else 5):
        previous = fixed
        fixed = re.sub(r",\s*([}\]])", r"\1", fixed)
        if not partial:
            fixed = re.sub(r",\s*$", "", fixed)
        if fixed == previous:
            break
    if fixed != raw:
        yield fixed
    translated = fixed.translate(_QUOTE_TRANSLATION)
    if translated != fixed:
        yield translated


def _embedded_objects(text: str) -> Iterator[str]:
    """从后往前找混排文本中可能完整的最外层对象。"""
    depth = 0
    end = 0
    for index in range(len(text) - 1, -1, -1):
        if text[index] == "}":
            if depth == 0:
                end = index + 1
            depth += 1
        elif text[index] == "{" and depth:
            depth -= 1
            if depth == 0:
                yield text[index:end]


def parse_provider_arguments(arguments: Any) -> Any:
    """兼容提供商返回的非标准参数，失败时由 LangChain 生成无效调用。"""
    if not arguments:
        return {}
    if isinstance(arguments, (dict, list)):
        return arguments
    raw = str(arguments).strip()
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except ValueError:
        pass
    for candidate in repaired_json_candidates(raw):
        try:
            return json.loads(candidate)
        except ValueError:
            continue
    for candidate in _embedded_objects(raw):
        try:
            result = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(result, dict):
            return result
    return None
