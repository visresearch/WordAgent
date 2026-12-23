"""将用户配置的 MCP 服务器加载为 LangChain 工具。"""

import asyncio
import concurrent.futures
import os
import sys
from pathlib import Path
from time import monotonic
from typing import Any
from uuid import uuid4

from app.core.config import get_user_settings_file
from app.core.logging import get_logger
from app.services.tools.mcp_results import serialize_result, truncate_result
from app.services.utils import get_env_int
from app.services.utils.serialization import to_jsonable
from app.services.utils.settings import proxy_url_from_settings, read_user_settings

logger = get_logger(__name__)


def _apply_proxy_to_environ(settings: dict) -> None:
    """同步用户代理配置，供 MCP 连接及子进程使用。"""
    proxy_url = proxy_url_from_settings(settings)
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        if proxy_url:
            os.environ[key] = proxy_url
        else:
            os.environ.pop(key, None)


_MCP_PREVIEW_MAX_CHARS = get_env_int("WORDAGENT_MCP_PREVIEW_MAX_CHARS", 100000)
_MCP_MODEL_MAX_CHARS = get_env_int("WORDAGENT_MCP_MODEL_MAX_CHARS", 100000)
# MCP 工具调用超时时间（秒），默认 300 秒
_MCP_TOOL_CALL_TIMEOUT_SECONDS = get_env_int("WORDAGENT_MCP_TOOL_TIMEOUT", 300)


def _emit_stream_event(event: dict[str, Any]) -> None:
    """Emit stream event if running inside a LangGraph tool context."""
    try:
        from langgraph.config import get_stream_writer

        writer = get_stream_writer()
        if writer:
            writer(event)
    except Exception:
        # 非流式上下文或获取 writer 失败时静默忽略
        pass


def _format_mcp_exception(exc: Exception) -> str:
    """Format exceptions (including ExceptionGroup) into a compact readable message."""
    base = str(exc).strip() or exc.__class__.__name__
    sub_errors = getattr(exc, "exceptions", None)
    if isinstance(sub_errors, (list, tuple)) and sub_errors:
        first = sub_errors[0]
        first_text = str(first).strip() or first.__class__.__name__
        return f"{base}; first sub-error: {first_text}"
    return base


def _server_enabled(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() not in {"0", "false", "off", "no"}
    return bool(value)


def _legacy_search(server: dict) -> bool:
    config = server.get("config")
    if not isinstance(config, dict):
        return False
    if config.get("builtin") == "open-websearch":
        return True
    # Only the exact npx defaults previously treated as built-in. Keep pinned and custom servers.
    if server.get("name") != "open-websearch" or config.get("command") not in ("npx", "npx.cmd"):
        return False
    if config.keys() - {"command", "args", "env", "transport", "type"} or config.get("env") not in (
        None,
        {},
        {"MODE": "stdio"},
    ):
        return False
    args = config.get("args")
    if isinstance(args, list) and args and args[0] in ("-y", "--yes"):
        args = args[1:]
    return args in (["open-websearch"], ["open-websearch@latest"])


def user_mcp_servers(servers: list) -> list[dict]:
    """Exclude retired built-ins and never start their former default npx commands."""
    return [s for s in servers if isinstance(s, dict) and not _legacy_search(s)]


def _load_mcp_server_configs(settings: dict | None = None) -> dict[str, dict[str, Any]]:
    """将用户配置转为 MultiServerMCPClient 格式。"""
    if settings is None:
        settings = read_user_settings(get_user_settings_file())
    mcp_servers = settings.get("mcpServers", [])
    if not isinstance(mcp_servers, list):
        return {}

    client_config: dict[str, dict[str, Any]] = {}
    for server in user_mcp_servers(mcp_servers):
        name = server.get("name", "").strip()
        config = server.get("config", {})
        if not _server_enabled(server.get("enabled", True)) or not name or not isinstance(config, dict):
            continue
        entry: dict[str, Any] = {}

        url = str(config.get("url") or config.get("endpoint") or "").strip()
        command = str(config.get("command") or "").strip()
        # 用户配置可能使用 "type" 或 "transport"
        transport = str(config.get("transport") or config.get("type") or "").strip()
        # 统一 transport 值（langchain-mcp-adapters 使用 "http" 表示 streamable HTTP）
        if transport in ("streamable_http", "streamable-http"):
            transport = "http"

        if url:
            entry["url"] = url
            # URL 类型的 MCP 服务器默认使用 streamable HTTP（兼容大多数现代 MCP 服务器）
            entry["transport"] = transport if transport in ("sse", "http") else "http"
            if isinstance(config.get("headers"), dict):
                entry["headers"] = config["headers"]
        elif command:
            entry["command"] = command
            if isinstance(config.get("args"), list):
                entry["args"] = config["args"]
            logger.debug(f"[MCP] {name}: command={command} args={entry.get('args')}")

            entry["transport"] = transport or "stdio"

            # 构建 env：从系统环境变量开始，叠加用户自定义 env 和 Python 目录
            # 必须继承完整的 os.environ，否则子进程缺少 TEMP/SYSTEMROOT 等关键变量
            merged_env = dict(os.environ)
            user_env = config.get("env") if isinstance(config.get("env"), dict) else {}
            if user_env:
                merged_env.update({str(k): str(v) for k, v in user_env.items()})
            python_dir = str(Path(sys.executable).parent)
            if python_dir not in merged_env.get("PATH", "").split(os.pathsep):
                merged_env["PATH"] = python_dir + os.pathsep + merged_env.get("PATH", "")
            entry["env"] = merged_env
        else:
            continue

        client_config[name] = entry

    return client_config


def _wrap_mcp_tool_for_sync(tool, loop: asyncio.AbstractEventLoop, call_timeout_seconds: int | None = None):
    """将异步 MCP 工具包装为同步可调用，通过主事件循环分派执行。"""
    from langchain_core.messages import ToolMessage
    from langchain_core.tools import StructuredTool, ToolException

    # 默认使用环境变量配置的超时时间
    if call_timeout_seconds is None:
        call_timeout_seconds = _MCP_TOOL_CALL_TIMEOUT_SECONDS

    def sync_fn(**kwargs):
        # 同名工具可能并发执行。每次尝试都要用独立的 ID 关联界面和历史记录。
        call_id = uuid4().hex
        event_fields = {"toolName": tool.name, "toolCallId": call_id}
        logger.debug(f"[MCP] ▶ 调用 {tool.name}，参数: {list(kwargs.keys())}")
        _emit_stream_event(
            {
                "type": "mcp_tool_call",
                **event_fields,
                "args": to_jsonable(kwargs),
                "content": f"🔧 调用 MCP 工具: {tool.name}",
            }
        )
        t0 = monotonic()
        # 只传 kwargs 时 LangChain 会只返回内容，丢掉 MCP isError 对应的 status。
        call = {"type": "tool_call", "name": tool.name, "id": call_id, "args": kwargs}
        future = asyncio.run_coroutine_threadsafe(tool.ainvoke(call), loop)
        try:
            result = future.result(timeout=call_timeout_seconds)
            # 序列化可能探测图片地址，预览和模型输出共享同一次解析。
            raw = serialize_result(result.content if isinstance(result, ToolMessage) else result)
            model_output, _ = truncate_result(raw, max_chars=_MCP_MODEL_MAX_CHARS)
            if isinstance(result, ToolMessage) and result.status == "error":
                raise ToolException(model_output)
            preview, truncated = truncate_result(raw, max_chars=_MCP_PREVIEW_MAX_CHARS)
            _emit_stream_event(
                {
                    "type": "mcp_tool_result",
                    **event_fields,
                    "outputPreview": preview,
                    "outputLength": len(raw),
                    "truncated": truncated,
                    "isError": False,
                    "content": f"✅ MCP 工具 {tool.name} 已返回结果",
                }
            )
            logger.debug(f"[MCP] ✅ {tool.name} 完成，耗时 {monotonic() - t0:.1f}s")
            return model_output
        except concurrent.futures.TimeoutError as exc:
            future.cancel()
            timeout_msg = f"MCP tool {tool.name} timed out after {call_timeout_seconds}s"
            _emit_stream_event(
                {
                    "type": "mcp_tool_result",
                    **event_fields,
                    "outputPreview": f"工具执行超时: {timeout_msg}",
                    "outputLength": 0,
                    "truncated": False,
                    "isError": True,
                    "content": f"⏰ MCP 工具 {tool.name} 执行超时",
                }
            )
            logger.error(f"[MCP] ❌ {tool.name} 超时，耗时 {monotonic() - t0:.1f}s，交由工具重试中间件处理")
            raise TimeoutError(timeout_msg) from exc
        except Exception as e:
            err_text = _format_mcp_exception(e)
            _emit_stream_event(
                {
                    "type": "mcp_tool_result",
                    **event_fields,
                    "outputPreview": f"工具执行失败: {err_text}",
                    "outputLength": 0,
                    "truncated": False,
                    "isError": True,
                    "content": f"⚠️ MCP 工具 {tool.name} 执行失败",
                }
            )
            if isinstance(e, ToolException):
                # 服务端已明确返回失败，原样交给模型判断，避免自动重放同一请求。
                logger.warning("[MCP] %s 返回错误：%s", tool.name, err_text)
                raise
            logger.error(
                f"[MCP] ❌ {tool.name} 失败，耗时 {monotonic() - t0:.1f}s，错误: {err_text}，交由工具重试中间件处理"
            )
            raise RuntimeError(f"MCP tool '{tool.name}' execution failed: {err_text}") from e

    return StructuredTool(
        name=tool.name,
        description=tool.description,
        func=sync_fn,
        args_schema=tool.args_schema,
        handle_tool_error=True,
    )


async def load_mcp_tools() -> tuple[list, list, list[dict[str, str]]]:
    """
    异步加载所有已配置的 MCP 服务器工具，每个服务器独立加载互不影响。

    返回的工具已包装为同步可调用，可在线程中通过 tool.invoke() 使用。
    返回值: (tools, clients, failed_servers) — clients 列表需在使用期间保持存活。
    failed_servers: [{"name": str, "error": str}]，用于前端状态展示。
    """
    # 根据用户配置设置代理环境变量，确保 MCP HTTP 请求也走代理
    settings = read_user_settings(get_user_settings_file())
    _apply_proxy_to_environ(settings)
    config = _load_mcp_server_configs(settings)
    if not config:
        logger.debug("[MCP] ℹ️ 未配置 MCP 服务器，跳过加载")
        return [], [], []

    try:
        from langchain_mcp_adapters.client import MultiServerMCPClient
    except ImportError as exc:
        logger.warning(f"[MCP] ⚠️ langchain-mcp-adapters 导入失败，跳过 MCP 工具加载: {exc}")
        return [], [], [{"name": "MCP", "error": f"MCP 依赖加载失败: {exc}"}]

    loop = asyncio.get_running_loop()
    all_tools: list = []
    live_clients: list = []
    failed_servers: list[dict[str, str]] = []

    for name, server_cfg in config.items():
        attempts = [server_cfg]
        if server_cfg.get("transport") == "sse":
            attempts.append({**server_cfg, "transport": "streamable_http"})
        for index, attempt in enumerate(attempts):
            try:
                client = MultiServerMCPClient({name: attempt})
                raw_tools = await client.get_tools()
                wrapped = [_wrap_mcp_tool_for_sync(tool, loop) for tool in raw_tools]
            except Exception as exc:
                if index + 1 < len(attempts):
                    logger.debug("MCP 服务器 %s 的 SSE 连接失败，尝试 streamable_http", name)
                    continue
                logger.exception("MCP 服务器 %s 加载失败：%s", name, exc)
                failed_servers.append({"name": name, "error": str(exc)})
            else:
                all_tools.extend(wrapped)
                live_clients.append(client)
                logger.debug("[MCP] %s 已加载工具：%s", name, [tool.name for tool in wrapped])
                break

    if all_tools:
        logger.debug(f"[MCP] 📊 共加载 {len(all_tools)} 个工具 (来自 {len(live_clients)} 个服务器)")
    else:
        logger.error("[MCP] ⚠️ 所有 MCP 服务器均加载失败，无可用工具")

    return all_tools, live_clients, failed_servers


def build_mcp_tools_prompt(mcp_tools: list) -> str:
    """Build system prompt text for available MCP tools."""
    if not mcp_tools:
        return ""

    lines = [
        "## External MCP Tools",
        "",
        "In addition to document tools, you can use these extra tools provided by MCP servers:",
        "",
    ]
    for t in mcp_tools:
        desc = t.description or "No description"
        # Use first line only
        first_line = desc.split("\n")[0].strip()
        lines.append(f"- `{t.name}`: {first_line}")

    lines.extend(
        [
            "",
            "Use these tools when their capabilities or data are needed for the request.",
            "Invocation pattern is the same as for built-in tools.",
        ]
    )

    return "\n".join(lines)
