"""Word ribbon images must be cacheable while frontend code stays fresh."""

import asyncio
import ssl
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from fastapi import FastAPI, WebSocket
from starlette.testclient import TestClient
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus

from app.services.integrations.office_certificates import generate_localhost_cert
from app.services.integrations.office_server import OfficeServer, _WindowsOfficeHTTP, office_app


@pytest.fixture
def static_server(tmp_path):
    resources = [
        "icon.png",
        "icon.svg",
        "image.jpg",
        "taskpane.html",
        "dialog.js",
        "style.css",
        "manifest.xml",
        "settings.json",
    ]
    for name in resources:
        (tmp_path / name).write_bytes(b"test resource")
    return TestClient(office_app(FastAPI(), tmp_path, 3000), base_url="https://localhost:3000")


@pytest.mark.parametrize(
    "path, content_type",
    [
        ("icon.png", "image/png"),
        ("icon.png?v=2", "image/png"),
        ("icon.svg", "image/svg+xml"),
        ("image.jpg", "image/jpeg"),
    ],
)
@pytest.mark.parametrize("method", ["GET", "HEAD"])
def test_image_responses_allow_office_caching(static_server, path, content_type, method):
    response = static_server.request(method, f"/{path}")
    assert response.status_code == 200
    assert response.headers["Content-Type"] == content_type
    assert response.headers["Access-Control-Allow-Origin"] == "*"
    for header in ("Cache-Control", "Pragma", "Expires"):
        assert header not in response.headers


@pytest.mark.parametrize("path", ["taskpane.html", "dialog.js?v=2", "style.css", "manifest.xml", "settings.json"])
def test_frontend_code_and_manifest_still_disable_caching(static_server, path):
    response = static_server.get(f"/{path}")
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-cache, no-store, must-revalidate"
    assert response.headers["Pragma"] == "no-cache"
    assert response.headers["Expires"] == "0"
    assert response.headers["Access-Control-Allow-Origin"] == "*"


def test_word_https_serves_pages_settings_and_both_websockets_on_api_loop(tmp_path):
    cert, key = generate_localhost_cert(tmp_path / "certs")
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "taskpane.html").write_text("Word")
    tls = ssl.create_default_context(cafile=str(cert))

    async def run():
        api = FastAPI()
        server = OfficeServer(api)

        @api.get("/api/settings")
        async def settings():
            assert asyncio.get_running_loop() is server.loop
            return {"ready": True}

        @api.post("/api/chat/providers/models")
        async def models(data: dict):
            return data

        @api.websocket("/api/chat/ws")
        @api.websocket("/api/mcp/bridge")
        async def echo(ws: WebSocket):
            await ws.accept()
            await ws.send_text(ws.url.path + " " + await ws.receive_text())
            await ws.close()

        port = await server.start(dist, cert, key, 0)
        origin = f"https://localhost:{port}"
        try:
            assert await server.start(dist, cert, key, port) == port
            with pytest.raises(OSError):
                await OfficeServer(api).start(dist, cert, key, port)
            async with httpx.AsyncClient(base_url=origin, verify=tls, trust_env=False) as client:
                assert (await client.get("/taskpane.html")).text == "Word"
                assert (await client.get("/api/settings")).json() == {"ready": True}
                data = {"model": "example"}
                response = await client.post("/api/chat/providers/models", json=data, headers={"Origin": origin})
                assert response.json() == data
                for headers in [{"Origin": "https://elsewhere.example"}, {"Host": "elsewhere.example"}]:
                    assert (await client.get("/api/settings", headers=headers)).status_code == 403
            for path in ("/api/chat/ws", "/api/mcp/bridge?host=word"):
                url = f"wss://localhost:{port}{path}"
                async with connect(url, ssl=tls, origin=origin, proxy=None) as ws:
                    await ws.send("OK")
                    assert await ws.recv() == path.split("?")[0] + " OK"
                with pytest.raises(InvalidStatus) as error:
                    async with connect(url, ssl=tls, origin="https://elsewhere.example", proxy=None):
                        pytest.fail("Unexpected cross-origin connection")
                assert error.value.response.status_code == 403
        finally:
            await server.stop()
        await server.start(dist, cert, key, port)
        await server.stop()
        with pytest.raises(FileNotFoundError):
            await server.start(dist, cert, tmp_path / "missing.key", port)
        await server.start(dist, cert, key, port)
        await server.stop()

    asyncio.run(run())


def test_windows_office_http_releases_only_idle_drained_connections():
    protocol = _WindowsOfficeHTTP.__new__(_WindowsOfficeHTTP)
    protocol.transport = Mock()
    protocol.transport.is_closing.return_value = False
    protocol.transport.get_write_buffer_size.return_value = 0
    protocol.cycle = SimpleNamespace(response_complete=False, keep_alive=True)
    protocol.shutdown()
    assert not protocol.cycle.keep_alive
    protocol.transport.abort.assert_not_called()

    protocol.cycle.response_complete = True
    protocol.transport.get_write_buffer_size.return_value = 512
    protocol.shutdown()
    protocol.transport.abort.assert_not_called()
    protocol.transport.close.assert_called_once()

    protocol.transport.get_write_buffer_size.return_value = 0
    protocol.timeout_keep_alive_handler()
    protocol.transport.abort.assert_called_once()
