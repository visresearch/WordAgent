"""将一次 MCP 调用的返回值转换为可预览、可提交给模型的文本。"""

import json
import re
from typing import Any
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from app.services.utils.serialization import to_jsonable


def truncate_result(text: str, max_chars: int = 1200) -> tuple[str, bool]:
    """Truncate oversized text to keep UI/model payload bounded."""
    if not text:
        return "", False
    if max_chars <= 0 or len(text) <= max_chars:
        return text, False

    # 保留头部信息，末尾追加截断提示，避免上下文无限膨胀。
    keep = max(0, max_chars - 80)
    omitted = max(0, len(text) - keep)
    truncated = f"{text[:keep]}\n\n...[内容过长，已截断 {omitted} 个字符]"
    return truncated, True


_IMG_EXT_PATTERN = re.compile(r"\.(?:png|jpe?g|gif|svg|webp|bmp|ico|tiff?)(?:$|[?\#])", re.IGNORECASE)
_RELATIVE_MD_IMAGE_PATTERN = re.compile(r"!\[[^\]]*\]\((?!https?://)([^)]+)\)", re.IGNORECASE)
_IMG_PATH_HINTS = ("/img/", "/image/", "/images/", "/photo/", "/photos/", "/afts/img/")
_IMAGE_URL_CACHE: dict[str, bool] = {}


def _is_image_url(url: str) -> bool:
    """Check whether a URL likely points to an image resource."""
    u = (url or "").strip()
    if not u:
        return False

    cached = _IMAGE_URL_CACHE.get(u)
    if cached is not None:
        return cached

    parsed = urlparse(u)
    if parsed.scheme not in {"http", "https"}:
        _IMAGE_URL_CACHE[u] = False
        return False

    path_lower = (parsed.path or "").lower()
    if _IMG_EXT_PATTERN.search(path_lower):
        _IMAGE_URL_CACHE[u] = True
        return True

    if any(hint in path_lower for hint in _IMG_PATH_HINTS):
        _IMAGE_URL_CACHE[u] = True
        return True

    # 对无后缀 URL 进行远端 Content-Type 探测
    is_img = _probe_image_content_type(u)
    _IMAGE_URL_CACHE[u] = is_img
    return is_img


def _probe_image_content_type(url: str) -> bool:
    """Probe remote URL headers/body to determine whether it's an image."""
    user_agent = "Mozilla/5.0"

    # 优先 HEAD，避免下载正文
    try:
        req = Request(url, headers={"User-Agent": user_agent}, method="HEAD")
        with urlopen(req, timeout=4) as resp:
            ctype = str(resp.headers.get("Content-Type", "")).lower()
            if ctype.startswith("image/"):
                return True
    except Exception:
        pass

    # 回退 GET + Range 仅读取极少字节
    try:
        req = Request(
            url,
            headers={
                "User-Agent": user_agent,
                "Range": "bytes=0-0",
            },
        )
        with urlopen(req, timeout=5) as resp:
            ctype = str(resp.headers.get("Content-Type", "")).lower()
            if ctype.startswith("image/"):
                return True
    except Exception:
        pass

    return False


def _extract_readable_text(value: Any) -> str | None:
    """Extract human-friendly text from common MCP payload shapes."""
    if isinstance(value, str):
        return value

    if isinstance(value, list):
        parts: list[str] = []
        for item in value:
            extracted = _extract_readable_text(item)
            if extracted:
                parts.append(extracted)
        return "\n".join(parts) if parts else None

    if isinstance(value, dict):
        # 常见文本字段优先
        for key in ("text", "content", "message", "summary"):
            v = value.get(key)
            if isinstance(v, str) and v.strip():
                return v

        # URL 字段单独处理（图片/资源链接）
        url = value.get("url")
        if isinstance(url, str) and url.strip():
            return url.strip()

        # 常见嵌套字段递归提取
        for key in ("output", "result", "data", "outputs", "items"):
            if key in value:
                extracted = _extract_readable_text(value.get(key))
                if extracted:
                    return extracted

    return None


def _strip_noise_lines(text: str) -> str:
    """Remove service metadata lines that are not user-facing content."""
    kept: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if re.match(r"(?i)^request\s*id\s*:", stripped):
            continue
        if re.match(r"(?i)^\*?note\s*:", stripped):
            continue
        kept.append(line)
    cleaned = "\n".join(kept)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _convert_image_url_lines_to_markdown(text: str) -> str:
    """Convert standalone image URL lines to Markdown image syntax for frontend rendering."""
    converted: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("http") and (" " not in stripped) and _is_image_url(stripped):
            converted.append(f"![MCP 图片]({stripped})")
        else:
            converted.append(line)
    return "\n".join(converted)


def _strip_relative_markdown_images(text: str) -> str:
    """Replace relative Markdown image links to avoid local 404 requests in frontend rendering."""

    def _repl(match: re.Match[str]) -> str:
        url = (match.group(1) or "").strip()
        return f"[图片链接已省略: {url}]" if url else "[图片链接已省略]"

    return _RELATIVE_MD_IMAGE_PATTERN.sub(_repl, text)


def serialize_result(result: Any) -> str:
    """Serialize MCP result into readable text for preview/model context."""
    extracted = _extract_readable_text(result)
    if extracted:
        raw = _convert_image_url_lines_to_markdown(_strip_noise_lines(extracted))
    else:
        # 兜底：没有可读文本时再展示结构化 JSON
        try:
            raw = json.dumps(to_jsonable(result), ensure_ascii=False, indent=2)
        except Exception:
            raw = str(result)

    return _strip_relative_markdown_images(raw)
