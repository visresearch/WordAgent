"""LangSmith 追踪配置。"""

import os
import sys
from pathlib import Path

from app.core.logging import get_logger

langsmith_logger = get_logger("langsmith")


def try_init_langsmith() -> bool:
    """尝试加载项目环境变量并初始化 LangSmith tracing。"""
    try:
        from dotenv import load_dotenv

        candidates: list[Path] = []
        if getattr(sys, "frozen", False):
            candidates.append(Path(sys.executable).parent / ".env")
            meipass = getattr(sys, "_MEIPASS", None)
            if meipass:
                candidates.append(Path(meipass) / ".env")

        backend_dir = Path(__file__).resolve().parents[3]
        candidates.append(backend_dir / ".env")
        candidates.append(Path.cwd() / ".env")

        seen: set[Path] = set()
        for env_path in candidates:
            try:
                resolved = env_path.resolve()
            except Exception:
                resolved = env_path
            if resolved in seen:
                continue
            seen.add(resolved)
            if resolved.exists():
                langsmith_logger.debug("加载环境配置：%s", resolved)
                load_dotenv(resolved, override=False)

        if os.environ.get("LANGSMITH_TRACING", "").lower() == "false":
            langsmith_logger.info("追踪已关闭")
            return False

        api_key = os.environ.get("LANGSMITH_API_KEY") or ""
        endpoint = os.environ.get("LANGSMITH_ENDPOINT") or "https://api.smith.langchain.com"
        project = os.environ.get("LANGSMITH_PROJECT") or "WordAgent"

        if api_key and project:
            os.environ["LANGCHAIN_API_KEY"] = api_key
            os.environ["LANGCHAIN_ENDPOINT"] = endpoint
            os.environ["LANGCHAIN_PROJECT"] = project
            os.environ["LANGCHAIN_TRACING_V2"] = "true"
            langsmith_logger.info("已启用运行追踪，项目：%s", project)
            return True

        langsmith_logger.warning("未启用运行追踪，API 密钥：%s，项目：%s", "已设置" if api_key else "未设置", project)
    except Exception as exc:
        langsmith_logger.exception("追踪服务初始化失败：%s", exc)
    return False
