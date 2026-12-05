"""Regression coverage for the shared backend/Uvicorn log levels."""

import subprocess
import sys
from pathlib import Path

import pytest

from app.core.logging import strip_ansi


@pytest.mark.parametrize("level", ["INFO", "DEBUG", "WARNING"])
def test_routine_logs_respect_level_after_uvicorn_configuration(tmp_path, level):
    log_file = tmp_path / "backend.log"
    # Isolate the global logging configuration from pytest's own handlers.
    script = """
import logging
import sys

import uvicorn

from app.core.logging import configure_logging, get_logger

configure_logging(level=sys.argv[1], log_file=sys.argv[2], force=True)
configure_logging(level=sys.argv[1], log_file=sys.argv[2], force=True)
uvicorn.Config(lambda scope, receive, send: None, log_config=None, log_level=None, access_log=True)

access = logging.getLogger('uvicorn.access')
for path, status in [('/api/version', 200), ('/jsplugindir/ribbon.xml', 304), ('/missing', 404), ('/failed', 500)]:
    access.info('%s - "%s %s HTTP/%s" %d', '127.0.0.1:12345', 'GET', path, '1.1', status)
access.warning('access warning')

server = logging.getLogger('uvicorn.error')
server.info('%s - "WebSocket %s" [accepted]', '127.0.0.1:12345', '/ws')
server.info('connection open')
server.info('connection closed')
server.info('%s - "WebSocket %s" 403', '127.0.0.1:12345', '/denied')
server.info('Started server process [%d]', 12345)
server.info('Waiting for application startup.')
server.info('Application startup complete.')
server.info('Uvicorn running on %s://%s:%d (Press CTRL+C to quit)', 'http', '127.0.0.1', 3880)
server.debug('server diagnostic')

for name in ('httpx', 'httpx2'):
    client = logging.getLogger(name)
    client.info('HTTP Request: %s %s "%s %d %s"', 'POST', 'https://example.test/ok', 'HTTP/1.1', 200, 'OK')
    client.info('HTTP Request: %s %s "%s %d %s"', 'POST', 'https://example.test/error', 'HTTP/1.1', 429, 'Too Many Requests')

logging.getLogger('mcp.server.lowlevel.server').info('Processing request of type %s', 'ListToolsRequest')
logging.getLogger('mcp.server.streamable_http_manager').info('StreamableHTTP session manager started')
get_logger('test').info('business event')
get_logger('test').debug('tool detail')
get_logger('test').error('business failure')
get_logger('app.services.agent.agent').info('[Agent] 开始处理请求')
get_logger('app.services.middleware.tool_normalization_and_logging').info('调用工具：读取文档（read_document）')
get_logger('langsmith').info('已启用运行追踪，项目：WordAgent')
logging.getLogger('langsmith.client').warning('trace upload failed')
"""
    result = subprocess.run(
        [sys.executable, "-c", script, level, str(log_file)],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        encoding="utf-8",
        check=True,
    )

    console = strip_ansi(result.stdout)
    saved = log_file.read_text(encoding="utf-8")
    assert console == saved
    assert "[WARNING][System] access warning" in console
    assert "[ERROR][System] business failure" in console
    assert "[WARNING][LangSmith] trace upload failed" in console
    assert "][uvicorn." not in console
    assert "][wence." not in console

    debug_messages = [
        "[DEBUG][System] HTTP 访问：GET /api/version（状态码 200，客户端 127.0.0.1:12345，HTTP/1.1）",
        "[DEBUG][System] HTTP 访问：GET /jsplugindir/ribbon.xml（状态码 304，客户端 127.0.0.1:12345，HTTP/1.1）",
        "[DEBUG][System] WebSocket 连接：/ws（已接受，客户端 127.0.0.1:12345）",
        "[DEBUG][System] WebSocket 连接已建立",
        "[DEBUG][System] WebSocket 连接已关闭",
        "[DEBUG][System] 服务进程已启动（进程号 12345）",
        "[DEBUG][System] 正在初始化应用",
        "[DEBUG][System] 应用初始化完成",
        "[DEBUG][System] API 服务已启动，访问地址：http://127.0.0.1:3880",
        "[DEBUG][System] server diagnostic",
        "[DEBUG][System] HTTP 请求：POST https://example.test/ok（状态码 200，HTTP/1.1 OK）",
        "[DEBUG][System] 正在处理 MCP 请求：ListToolsRequest",
        "[DEBUG][System] MCP HTTP 会话管理器已启动",
        "[DEBUG][System] tool detail",
    ]
    for message in debug_messages:
        assert (message in console) == (level == "DEBUG")
        assert message.replace("[DEBUG]", "[INFO]", 1) not in console

    info_messages = [
        "[INFO][System] HTTP 访问：GET /missing（状态码 404，客户端 127.0.0.1:12345，HTTP/1.1）",
        "[INFO][System] HTTP 访问：GET /failed（状态码 500，客户端 127.0.0.1:12345，HTTP/1.1）",
        "[INFO][System] WebSocket 连接：/denied（状态码 403，客户端 127.0.0.1:12345）",
        "[INFO][System] HTTP 请求：POST https://example.test/error（状态码 429，HTTP/1.1 Too Many Requests）",
        "[INFO][System] business event",
        "[INFO][Agent] 开始处理请求",
        "[INFO][Agent] 调用工具：读取文档（read_document）",
        "[INFO][LangSmith] 已启用运行追踪，项目：WordAgent",
    ]
    for message in info_messages:
        assert (message in console) == (level != "WARNING")
        assert message.replace("[INFO]", "[DEBUG]", 1) not in console
