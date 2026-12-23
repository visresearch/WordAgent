"""文档工具与编辑器的请求、回执和完成事件。"""

from typing import Any
from uuid import uuid4

from langgraph.config import get_stream_writer

from app.services.tools.callback import wait_for_frontend_response


class EditorRequest:
    """为一次编辑器操作的发送、等待和完成通知复用同一个 requestId。"""

    def __init__(self) -> None:
        self.id = str(uuid4())
        self._writer = get_stream_writer()

    def status(self, content: str) -> None:
        if self._writer:
            self._writer({"type": "status", "content": content})

    def emit(self, kind: str, **fields: Any) -> None:
        if self._writer:
            self._writer({"type": kind, "requestId": self.id, **fields})

    def send(self, kind: str, *, timeout: float | None = None, **fields: Any) -> dict | None:
        if not self._writer:
            return None
        self.emit(kind, **fields)
        if timeout is None:
            return wait_for_frontend_response(self.id)
        return wait_for_frontend_response(self.id, timeout=timeout)

    def mutation_result(self, response: dict | None, *, warning: str, **fields: Any) -> dict:
        """保留写入的三种结果。未确认不等于失败，不能盲目重试。"""
        reply = response or {}
        stopped = reply.get("type") == "stop" or reply.get("error") == "stopped_by_user"
        error = "stopped_by_user" if stopped else reply.get("error")
        success = reply.get("success")
        if error or success is False:
            success = False
        elif success is not True:
            success = None

        result = {"success": success, **fields, "requestId": self.id}
        if error:
            result["error"] = str(error)
        elif response is None:
            result["warning"] = warning
        return result
