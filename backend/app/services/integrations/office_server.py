"""Serve Word's pages and API on one loopback HTTPS origin."""

import asyncio
import errno
import socket
import sys
from pathlib import Path

import uvicorn
from starlette.applications import Starlette
from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse
from starlette.routing import Mount
from starlette.staticfiles import StaticFiles
from uvicorn.protocols.http.auto import AutoHTTPProtocol


class _WindowsOfficeHTTP(AutoHTTPProtocol):
    """Avoid the Windows Proactor TLS shutdown race with idle WebView2 sockets.

    A WebView can reset a timed-out connection during TLS close, leaving the
    Proactor transport attached to the server (WinError 10054). Only release
    idle, drained HTTP transports. Uvicorn owns active responses and upgrades.
    """

    def _release_idle(self):
        if self.transport.is_closing():
            return True
        if self.cycle is not None and not self.cycle.response_complete:
            return False
        if self.transport.get_write_buffer_size():
            return False
        self.transport.abort()
        return True

    def timeout_keep_alive_handler(self):
        if not self._release_idle():
            super().timeout_keep_alive_handler()

    def shutdown(self):
        if not self._release_idle():
            super().shutdown()


class OfficeFiles(StaticFiles):
    # Word replaces ribbon icons with a generic image when caching is disabled.
    images = {".png", ".svg", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".ico"}
    media_types = {
        ".js": "application/javascript",
        ".html": "text/html",
        ".css": "text/css",
        ".xml": "application/xml",
        ".json": "application/json",
        ".png": "image/png",
        ".svg": "image/svg+xml",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
    }

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        extension = Path(path).suffix.lower()
        if extension in self.media_types:
            response.headers["Content-Type"] = self.media_types[extension]
        if extension not in self.images:
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        response.headers["Access-Control-Allow-Origin"] = "*"
        return response


def office_app(api, directory: Path, port: int):
    files = Starlette(routes=[Mount("/", app=OfficeFiles(directory=directory))])
    host = f"localhost:{port}"

    async def dispatch(scope, receive, send):
        is_socket = scope["type"] == "websocket"
        if scope["path"].startswith("/api/"):
            headers = Headers(scope=scope)
            origin = headers.get("origin")
            if headers.get("host") != host or (origin is not None and origin != f"https://{host}"):
                if is_socket:
                    await send({"type": "websocket.close", "code": 1008})
                else:
                    await PlainTextResponse("Forbidden", status_code=403)(scope, receive, send)
                return
            await api(scope, receive, send)
        elif is_socket:
            await send({"type": "websocket.close", "code": 1008})
        else:
            await files(scope, receive, send)

    return dispatch


def _bind_loopback(family, address, port):
    listener = socket.socket(family, socket.SOCK_STREAM)
    try:
        if family == socket.AF_INET6:
            listener.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((address, port))
        return listener
    except OSError:
        listener.close()
        raise


class OfficeServer:
    """The desktop controls this listener on the running FastAPI event loop.

    Word and WPS must share the checkpointer, pending requests and MCP sockets.
    A second lifespan or a second asyncio loop would break that ownership.
    """

    def __init__(self, api):
        self.loop = asyncio.get_running_loop()
        self.api = api
        self._server = None
        self._task = None
        self._port = None
        self._lock = asyncio.Lock()

    async def start(self, directory: Path, cert: Path, key: Path, port: int = 3000):
        async with self._lock:
            if self._task is not None and not self._task.done():
                return self._port
            # Pre-bind so a busy Office port raises OSError instead of Uvicorn
            # exiting the main API loop. localhost can resolve to either family.
            sockets = [_bind_loopback(socket.AF_INET, "127.0.0.1", port)]
            port = sockets[0].getsockname()[1]
            task = None
            try:
                if socket.has_ipv6:
                    try:
                        sockets.append(_bind_loopback(socket.AF_INET6, "::1", port))
                    except OSError as exc:
                        if exc.errno not in {errno.EADDRNOTAVAIL, errno.EAFNOSUPPORT}:
                            raise
                config = uvicorn.Config(
                    office_app(self.api, directory, port),
                    http=_WindowsOfficeHTTP if sys.platform == "win32" else "auto",
                    lifespan="off",
                    proxy_headers=False,
                    log_config=None,
                    access_log=False,
                    ssl_keyfile=str(key),
                    ssl_certfile=str(cert),
                    ws_ping_interval=60,
                    ws_ping_timeout=180,
                    timeout_graceful_shutdown=3,
                )
                server = uvicorn.Server(config)
                task = self.loop.create_task(server.serve(sockets=sockets), name="word-https")
                async with asyncio.timeout(10):
                    while not server.started:
                        if task.done():
                            await task
                            raise RuntimeError("Office HTTPS server did not start")
                        await asyncio.sleep(0.01)
                self._server, self._task, self._port = server, task, port
                return port
            except BaseException:
                if task is not None and not task.done():
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
                for listener in sockets:
                    listener.close()
                raise

    async def stop(self):
        async with self._lock:
            if self._task is not None:
                self._server.should_exit = True
                try:
                    await self._task
                finally:
                    self._server = self._task = self._port = None
