"""Exercise the built-in MCP in source checkouts and in each native release build."""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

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
    monkeypatch.setattr(mcp_tools, "_cached_websearch_tools", None)
    return path


def test_websearch_runtime_paths(tmp_path, monkeypatch):
    relative = Path("resources") / "builtin_mcp" / NAME
    source = Path(__file__).resolve().parents[1] / relative
    assert (source / "package.json").is_file()
    assert mcp_tools._websearch_runtime_dir() == source / "dist"

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert mcp_tools._websearch_runtime_dir() == tmp_path / relative


def test_builtin_default_toggle_and_custom_servers(settings_file, monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(settings_file.parent / "app"), raising=False)
    server = {"name": NAME, "config": CONFIG, "enabled": True}
    assert asyncio.run(settings.get_settings()).mcpServers == [server]
    assert list(mcp_tools._load_mcp_server_configs()) == [NAME]
    assert not settings_file.exists()

    custom = {"name": "external", "config": {"url": "https://example.org/mcp"}}
    settings_file.write_text(json.dumps({"mcpServers": [custom]}))
    model = asyncio.run(settings.get_settings())
    assert model.mcpServers == [server, custom]
    model.mcpServers[0]["enabled"] = False
    asyncio.run(settings.save_settings(settings.UserSettings(mcpServers=model.mcpServers)))
    assert asyncio.run(settings.get_settings()).mcpServers == model.mcpServers
    assert mcp_tools._load_mcp_server_configs() == {"external": {"url": custom["config"]["url"], "transport": "http"}}
    assert "_internal" not in settings_file.read_text()


def test_same_name_user_server_keeps_its_configuration(settings_file):
    server = {"name": NAME, "config": {"url": "https://example.org/mcp"}, "enabled": False}
    settings_file.write_text(json.dumps({"mcpServers": [server]}))
    assert asyncio.run(settings.get_settings()).mcpServers == [server]
    assert not mcp_tools._load_mcp_server_configs()


def test_plain_npx_settings_use_bundled_node_without_rewriting_file(settings_file):
    config = {"command": "npx", "args": ["-y", "open-websearch@latest"], "env": {"MODE": "stdio"}}
    server = {"name": NAME, "config": config}
    original = json.dumps({"mcpServers": [server]})
    settings_file.write_text(original)
    assert mcp_tools._load_mcp_server_configs()[NAME]["builtin"] == NAME
    assert settings_file.read_text() == original
    config["args"][-1] = "open-websearch@1.0.0"
    assert mcp_tools.with_builtin_mcp([server]) == [server]


def test_builtin_settings_cannot_override_command_or_environment(settings_file, monkeypatch):
    root = settings_file.parent / "文策 AI"
    monkeypatch.setattr(mcp_tools, "_websearch_runtime_dir", lambda: root)
    config = {**CONFIG, "command": "npx", "args": ["x"], "env": {"NODE_OPTIONS": "custom"}, "transport": "http"}
    settings_file.write_text(
        json.dumps(
            {
                "mcpServers": [{"name": NAME, "config": config}],
                "proxy": {"enabled": True, "host": "localhost", "port": 1234},
            }
        )
    )
    cfg = mcp_tools._load_mcp_server_configs()[NAME]
    assert Path(cfg["command"]) == root / ("node.exe" if sys.platform == "win32" else "node")
    assert cfg["args"] == [str(root / "open-websearch.mjs")]
    assert cfg["transport"] == cfg["env"]["MODE"] == "stdio"
    assert cfg["env"]["USE_PROXY"] == "true"
    assert cfg["env"]["PROXY_URL"] == "http://localhost:1234"
    assert "NODE_OPTIONS" not in cfg["env"]


def test_missing_builtin_reports_failure_without_running_user_command(settings_file, monkeypatch):
    monkeypatch.setattr(mcp_tools, "_websearch_runtime_dir", lambda: settings_file.parent)
    payload = settings.MCPServerTestRequest(config={**CONFIG, "command": sys.executable})
    result = asyncio.run(settings.test_mcp_server(payload))
    assert not result["success"] and NAME in result["message"]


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


@pytest.fixture
def websearch_runtime(settings_file, monkeypatch):
    if os.environ.get("WENCE_TEST_PACKAGED_MCP") == "1":
        bundle = Path(__file__).resolve().parents[1] / "dist" / "wence_ai" / "_internal"
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)
        assert (mcp_tools._websearch_runtime_dir() / "THIRD_PARTY_NOTICES.txt").is_file()
    elif not (mcp_tools._websearch_runtime_dir() / "open-websearch.mjs").exists():
        pytest.skip("Build backend/resources/builtin_mcp/open-websearch to test native stdio")

    monkeypatch.setenv("PATH", str(settings_file.parent))
    monkeypatch.setattr(mcp_tools, "_apply_proxy_to_environ", lambda: None)
    monkeypatch.chdir(settings_file.parent)
    return mcp_tools._websearch_connection()


def test_stdio_startup_is_quiet(websearch_runtime):
    request = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "wence-test", "version": "1"},
        },
    }
    result = subprocess.run(
        [websearch_runtime["command"], *websearch_runtime["args"]],
        env={**os.environ, **websearch_runtime["env"]},
        input=json.dumps(request) + "\n",
        capture_output=True,
        encoding="utf-8",
        timeout=15,
        check=True,
    )
    assert result.stderr == ""
    assert "tools" in json.loads(result.stdout)["result"]["capabilities"]


def test_stdio_without_system_node(websearch_runtime, monkeypatch):
    async def check():
        tools, clients, failures = await mcp_tools.load_mcp_tools()
        assert not failures and len(clients) == 1
        assert {f"{NAME}_search", f"{NAME}_fetchWebContent"} <= {tool.name for tool in tools}
        # A second turn uses cached definitions. Testing a connection always probes the executable.
        probe = AsyncMock(wraps=clients[0].get_tools)
        monkeypatch.setattr(type(clients[0]), "get_tools", probe)
        again, _, errors = await mcp_tools.load_mcp_tools()
        assert not errors and again[0] is not tools[0]
        probe.assert_not_awaited()
        reply = await settings.test_mcp_server(settings.MCPServerTestRequest(config=CONFIG))
        assert reply["success"], reply
        probe.assert_awaited_once()

    asyncio.run(check())
