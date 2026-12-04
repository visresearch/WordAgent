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
server.info('Application startup complete.')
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
    assert "[WARNING][uvicorn.access] access warning" in console
    assert "[ERROR][wence.test] business failure" in console

    debug_messages = [
        '[DEBUG][uvicorn.access] 127.0.0.1:12345 - "GET /api/version HTTP/1.1" 200',
        '[DEBUG][uvicorn.access] 127.0.0.1:12345 - "GET /jsplugindir/ribbon.xml HTTP/1.1" 304',
        '[DEBUG][uvicorn.error] 127.0.0.1:12345 - "WebSocket /ws" [accepted]',
        "[DEBUG][uvicorn.error] connection open",
        "[DEBUG][uvicorn.error] connection closed",
        "[DEBUG][uvicorn.error] server diagnostic",
        '[DEBUG][httpx] HTTP Request: POST https://example.test/ok "HTTP/1.1 200 OK"',
        '[DEBUG][httpx2] HTTP Request: POST https://example.test/ok "HTTP/1.1 200 OK"',
        "[DEBUG][mcp.server.lowlevel.server] Processing request of type ListToolsRequest",
        "[DEBUG][mcp.server.streamable_http_manager] StreamableHTTP session manager started",
        "[DEBUG][wence.test] tool detail",
    ]
    for message in debug_messages:
        assert (message in console) == (level == "DEBUG")
        assert message.replace("[DEBUG]", "[INFO]", 1) not in console

    info_messages = [
        '[INFO][uvicorn.access] 127.0.0.1:12345 - "GET /missing HTTP/1.1" 404',
        '[INFO][uvicorn.access] 127.0.0.1:12345 - "GET /failed HTTP/1.1" 500',
        '[INFO][uvicorn.error] 127.0.0.1:12345 - "WebSocket /denied" 403',
        "[INFO][uvicorn.error] Application startup complete.",
        '[INFO][httpx] HTTP Request: POST https://example.test/error "HTTP/1.1 429 Too Many Requests"',
        '[INFO][httpx2] HTTP Request: POST https://example.test/error "HTTP/1.1 429 Too Many Requests"',
        "[INFO][wence.test] business event",
    ]
    for message in info_messages:
        assert (message in console) == (level != "WARNING")
        assert message.replace("[INFO]", "[DEBUG]", 1) not in console
