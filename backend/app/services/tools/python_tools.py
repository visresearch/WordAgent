"""Request-scoped Python calculations in a separate, resource-limited process."""

from __future__ import annotations

import base64
import json
import multiprocessing
import tempfile
import threading
from time import monotonic

import psutil
from langchain_core.tools import BaseTool, ToolException
from pydantic import PrivateAttr

from app.services.documents.image_storage import save_image_bytes
from app.services.python_sandbox import MAX_OUTPUT, MAX_PNG_BYTES, MAX_QUERY, MAX_REPLY, worker
from app.services.utils import strip_code_fence

from .callback import _current_stop_event

_TIMEOUT = 15.0
_MAX_RSS = 512 * 1024**2


def _result(data: bytes) -> str:
    # Never deserialize Python objects or take an output path from the worker.
    reply = json.loads(data)
    if "error" in reply:
        raise ToolException(f"Python 受限执行失败：{reply['error']}")
    output, charts = reply["output"], reply["charts"]
    if not isinstance(output, str) or len(output) > MAX_OUTPUT or len(charts) > 4:
        raise ValueError("Invalid worker output")
    remaining = MAX_PNG_BYTES
    for encoded in charts:
        png = base64.b64decode(encoded, validate=True)
        remaining -= len(png)
        if remaining < 0 or not png.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("Invalid chart")
        save_image_bytes(png, "image/png")
    return output


class PythonTool(BaseTool):
    name: str = "Python_REPL"
    description: str = "Run a restricted Python calculation."
    handle_tool_error: bool = True
    _lock: threading.Lock = PrivateAttr(default_factory=threading.Lock)
    _process: multiprocessing.Process | None = PrivateAttr(default=None)
    _directory: tempfile.TemporaryDirectory | None = PrivateAttr(default=None)
    _channel = PrivateAttr(default=None)

    @property
    def is_running(self) -> bool:
        return self._process is not None

    def _start(self):
        ctx = multiprocessing.get_context("spawn")
        self._directory = tempfile.TemporaryDirectory(prefix="wence-python-", ignore_cleanup_errors=True)
        self._channel, child = ctx.Pipe()
        with child:
            process = ctx.Process(target=worker.run, args=(child, self._directory.name), daemon=True)
            process.start()
            self._process = process

    def _discard(self):
        if self._channel is not None:
            self._channel.close()
            self._channel = None
        if self._process is not None:
            if self._process.is_alive():
                self._process.kill()
            self._process.join()
            self._process.close()
            self._process = None
        if self._directory is not None:
            self._directory.cleanup()
            self._directory = None

    def close(self):
        with self._lock:
            self._discard()

    def _run(self, query: str) -> str:
        code = strip_code_fence(query).encode("utf-8")
        if not code or len(code) > MAX_QUERY:
            raise ToolException("Python 代码不能为空或超过 32 KB。")
        stop = _current_stop_event.get()
        with self._lock:
            deadline = monotonic() + _TIMEOUT
            try:
                if stop is not None and stop.is_set():
                    raise ToolException("Python 执行已停止。")
                if self._process is None or not self._process.is_alive():
                    self._discard()
                    self._start()
                process = psutil.Process(self._process.pid)
                self._channel.send_bytes(code)
                while True:
                    ready = self._channel.poll(0.05)
                    if stop is not None and stop.is_set():
                        raise ToolException("Python 执行已停止。")
                    if monotonic() >= deadline:
                        raise ToolException("Python 执行超时，已终止运行并清空变量。")
                    if process.memory_info().rss > _MAX_RSS:
                        raise ToolException("Python 内存超限，已终止运行并清空变量。")
                    if ready:
                        data = self._channel.recv_bytes(MAX_REPLY)
                        break
            except ToolException:
                self._discard()
                raise
            except (OSError, EOFError, psutil.Error, RuntimeError) as exc:
                self._discard()
                raise ToolException("Python 隔离进程不可用或已退出，变量已清空。") from exc
            try:
                return _result(data)
            except (ValueError, KeyError, TypeError, OSError) as exc:
                self._discard()
                raise ToolException("Python 结果无效或图片保存失败。") from exc


def build_python_repl(description: str) -> PythonTool:
    return PythonTool(description=description) if description else PythonTool()


__all__ = ["build_python_repl"]
