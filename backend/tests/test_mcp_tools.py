"""Third-party MCP tools and migration from the former bundled search server."""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from langchain_core.tools import StructuredTool, ToolException

from app.api.routes import settings
from app.services.tools import mcp_tools

NAME = "open-websearch"
CONFIG = {"builtin": NAME, "transport": "stdio"}


@pytest.fixture
def settings_file(tmp_path, monkeypatch):
    path = tmp_path / "user_settings.json"
    monkeypatch.setenv("WENCE_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "SETTINGS_FILE", path)
    monkeypatch.setattr(settings, "load_model_parameters", lambda: {})
    monkeypatch.setattr(settings, "save_model_parameters", lambda providers, save: save())
    return path


@pytest.mark.parametrize("enabled", [True, False])
def test_retired_web_search_does_not_launch_node_or_change_custom_servers(settings_file, enabled):
    legacy = {"name": NAME, "config": CONFIG, "enabled": enabled}
    old_npx = {"name": NAME, "config": {"command": "npx", "args": ["-y", "open-websearch@latest"]}}
    custom = {"name": "external", "config": {"url": "https://example.org/mcp"}}
    original = json.dumps({"mcpServers": [legacy, old_npx, custom]})
    settings_file.write_text(original)
    model = asyncio.run(settings.get_settings())
    assert model.mcpServers == [custom]
    assert mcp_tools._load_mcp_server_configs() == {"external": {"url": custom["config"]["url"], "transport": "http"}}
    assert settings_file.read_text() == original
    asyncio.run(settings.save_settings(settings.UserSettings(language="en-US")))
    assert json.loads(settings_file.read_text())["mcpServers"] == [custom]


def test_custom_websearch_install_is_not_removed(settings_file):
    pinned = {"name": NAME, "config": {"command": "npx", "args": ["-y", "open-websearch@1.0.0"]}}
    settings_file.write_text(json.dumps({"mcpServers": [pinned]}))
    assert asyncio.run(settings.get_settings()).mcpServers == [pinned]
    assert mcp_tools._load_mcp_server_configs()[NAME]["args"] == pinned["config"]["args"]


def test_mcp_wrapper_preserves_server_errors_and_pairs_parallel_calls(monkeypatch):
    events = []
    monkeypatch.setattr(mcp_tools, "_emit_stream_event", events.append)

    async def fetch(url: str):
        """Fetch a test page."""
        if url == "blocked":
            raise ToolException("Page blocked")
        return [{"type": "text", "text": "Page content"}]

    async def check():
        raw = StructuredTool.from_function(coroutine=fetch, handle_tool_error=True)
        tool = mcp_tools._wrap_mcp_tool_for_sync(raw, asyncio.get_running_loop())

        async def invoke(url):
            call = {"type": "tool_call", "id": url, "name": tool.name, "args": {"url": url}}
            return await asyncio.to_thread(tool.invoke, call)

        success, failed = await asyncio.gather(invoke("ok"), invoke("blocked"))
        assert (success.status, success.content) == ("success", "Page content")
        assert (failed.status, failed.content, failed.tool_call_id) == ("error", "Page blocked", "blocked")

    asyncio.run(check())
    calls = {e["toolCallId"]: e["args"]["url"] for e in events if e["type"] == "mcp_tool_call"}
    results = [e for e in events if e["type"] == "mcp_tool_result"]
    assert len(calls) == len(results) == 2
    assert {calls[e["toolCallId"]]: e["isError"] for e in results} == {"ok": False, "blocked": True}


def test_mcp_fallback_only_for_sse_and_isolates_failed_servers(monkeypatch):
    from langchain_mcp_adapters import client

    attempts = []

    async def ready():
        """Return a test result."""
        return "ok"

    class FakeClient:
        def __init__(self, config):
            self.name, options = next(iter(config.items()))
            self.transport = options["transport"]

        async def get_tools(self):
            attempts.append((self.name, self.transport))
            if self.transport != "streamable_http":
                raise ValueError("unavailable")
            return [StructuredTool.from_function(coroutine=ready)]

    servers = {"legacy": {"transport": "sse"}, "other": {"transport": "http"}}
    monkeypatch.setattr(client, "MultiServerMCPClient", FakeClient)
    monkeypatch.setattr(mcp_tools, "read_user_settings", lambda _: {})
    monkeypatch.setattr(mcp_tools, "_apply_proxy_to_environ", lambda _: None)
    monkeypatch.setattr(mcp_tools, "_load_mcp_server_configs", lambda _: servers)
    tools, clients, failures = asyncio.run(mcp_tools.load_mcp_tools())
    assert attempts == [("legacy", "sse"), ("legacy", "streamable_http"), ("other", "http")]
    assert [t.name for t in tools] == ["ready"]
    assert [c.name for c in clients] == ["legacy"]
    assert failures == [{"name": "other", "error": "unavailable"}]
    assert servers["legacy"]["transport"] == "sse"


def test_windowed_gui_supplies_child_stderr_and_exits_cleanly():
    # Use a fresh interpreter to include the final flush after atexit handlers.
    program = """
import os, sys
from gui.views.console_interface import OutputBuffer
sys.stderr = None
OutputBuffer.install()
os.fstat(sys.stderr.fileno())
sys.stderr.write("MCP diagnostics")
sys.stderr.flush()
"""
    subprocess.run(
        [sys.executable, "-c", program],
        cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        check=True,
        timeout=30,
    )
