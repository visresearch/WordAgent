"""供模型、记忆和 MCP 共用的用户配置读取。"""

import json
import re
from pathlib import Path

from app.core.logging import get_logger

logger = get_logger(__name__)


def read_user_settings(path: Path) -> dict:
    """只读配置时允许文件缺失。写入和迁移时仍应严格校验原始文件。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (ValueError, OSError) as exc:
        logger.warning("读取用户配置失败：%s", exc)
        return {}
    return data if isinstance(data, dict) else {}


def proxy_url_from_settings(settings: dict) -> str | None:
    proxy = settings.get("proxy")
    if not isinstance(proxy, dict) or not proxy.get("enabled"):
        return None
    host = str(proxy.get("host") or "").strip()
    port = proxy.get("port")
    return f"http://{host}:{port}" if host and port else None


def normalize_base_url(base_url: str) -> str:
    """连接测试和正式请求共用 OpenAI 兼容接口版本路径。"""
    url = (base_url or "").rstrip("/")
    if not url or re.search(r"/v\d+$", url):
        return url
    return f"{url}/v1"
