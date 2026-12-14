"""终端界面 - 使用 qfluentwidgets 组件 + QWidget 基类

核心思路：
  OutputBuffer 在后端服务启动前替换 sys.stdout/stderr，
  这样 uvicorn / logging 等拿到的 stream 引用也是我们的 wrapper。
  ConsoleInterface 通过 QTimer 以 100 ms 间隔轮询缓冲区并显示。
"""

import atexit
import os
import sys
import threading
from collections import deque

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QFont, QTextCursor, QColor, QTextCharFormat
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPlainTextEdit,
)
from qfluentwidgets import (
    SubtitleLabel,
    CaptionLabel,
    PushButton,
    FluentIcon,
    CardWidget,
    InfoBar,
    InfoBarPosition,
)
from gui.desktop.theme import SECONDARY_TEXT
from gui.i18n import t


# ────────────────────────────────────────────────────────────
# 线程安全输出缓冲区（不依赖 Qt，可在任何时机安装）
# ────────────────────────────────────────────────────────────


class OutputBuffer:
    """全局单例，替换 sys.stdout / sys.stderr 并缓冲所有输出"""

    _instance: "OutputBuffer | None" = None

    class _Stream:
        """伪装成文件对象的 wrapper"""

        def __init__(self, buf: "OutputBuffer", name: str, original):
            self._buf = buf
            self._name = name
            self.original = original
            self.encoding = getattr(original, "encoding", "utf-8")
            self._null_fd = None

        def write(self, text: str):
            if text:
                if self.original:
                    self.original.write(text)
                with self._buf._lock:
                    self._buf._deque.append((self._strip_ansi(text), self._name))

        def flush(self):
            if self.original:
                self.original.flush()

        def fileno(self):
            if self.original:
                return self.original.fileno()
            # Windowed Windows builds have no stderr. stdio MCP children need
            # a real handle, but the GUI stream must stay flushable at exit.
            if self._null_fd is None:
                self._null_fd = os.open(os.devnull, os.O_WRONLY)
                atexit.register(os.close, self._null_fd)
            return self._null_fd

        def isatty(self):
            return False

        @staticmethod
        def _strip_ansi(text: str) -> str:
            try:
                from app.core.logging import strip_ansi

                return strip_ansi(text)
            except Exception:
                return text

    def __init__(self):
        self._deque: deque = deque(maxlen=50000)
        self._lock = threading.Lock()
        self.stdout_stream = self._Stream(self, "stdout", sys.stdout)
        self.stderr_stream = self._Stream(self, "stderr", sys.stderr)

    @classmethod
    def install(cls) -> "OutputBuffer":
        """替换 sys.stdout / sys.stderr，返回单例"""
        if cls._instance is None:
            cls._instance = cls()
            sys.stdout = cls._instance.stdout_stream  # type: ignore[assignment]
            sys.stderr = cls._instance.stderr_stream  # type: ignore[assignment]
        return cls._instance

    @classmethod
    def get(cls) -> "OutputBuffer | None":
        return cls._instance

    def drain(self) -> list[tuple[str, str]]:
        """取出并清空缓冲区，返回 [(text, stream_name), ...]"""
        with self._lock:
            items = list(self._deque)
            self._deque.clear()
            return items


# ────────────────────────────────────────────────────────────
# 终端界面
# ────────────────────────────────────────────────────────────


class ConsoleInterface(QWidget):
    """终端输出界面"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("consoleInterface")
        self._maxLines = 5000

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(12)

        # --- 标题栏 ---
        header = QHBoxLayout()
        header.setSpacing(10)

        self._title_label = SubtitleLabel(t("console.title"), self)
        header.addWidget(self._title_label)
        header.addStretch(1)

        self._openLogDirBtn = PushButton(FluentIcon.FOLDER, t("console.buttons.logDir"), self)
        self._openLogDirBtn.setToolTip(t("console.tooltips.logDir"))
        self._openLogDirBtn.clicked.connect(self._openLogDir)
        header.addWidget(self._openLogDirBtn)

        self._clearBtn = PushButton(FluentIcon.DELETE, t("console.buttons.clear"), self)
        self._clearBtn.setToolTip(t("console.tooltips.clear"))
        self._clearBtn.clicked.connect(self._clearLog)
        header.addWidget(self._clearBtn)

        self._scrollBtn = PushButton(FluentIcon.DOWN, t("console.buttons.bottom"), self)
        self._scrollBtn.setToolTip(t("console.tooltips.bottom"))
        self._scrollBtn.clicked.connect(self._scrollToBottom)
        header.addWidget(self._scrollBtn)

        layout.addLayout(header)

        self._hint_label = CaptionLabel(t("console.hint"), self)
        self._hint_label.setTextColor(*SECONDARY_TEXT)
        layout.addWidget(self._hint_label)

        # --- 日志区（包裹在 CardWidget 中） ---
        card = CardWidget(self)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(2, 2, 2, 2)

        self._textEdit = QPlainTextEdit(card)
        self._textEdit.setReadOnly(True)
        self._textEdit.setFont(QFont("Consolas, Menlo, monospace", 11))
        self._textEdit.setStyleSheet(
            """
            QPlainTextEdit {
                background: #1e1e1e;
                color: #d4d4d4;
                border: none;
                border-radius: 6px;
                padding: 8px;
                selection-background-color: #264f78;
            }
            """
        )
        self._textEdit.setLineWrapMode(QPlainTextEdit.NoWrap)
        card_layout.addWidget(self._textEdit)
        layout.addWidget(card, 1)

        # --- 从全局 OutputBuffer 轮询 ---
        self._buf = OutputBuffer.get()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._pollBuffer)
        self._timer.start(100)
        self._pollBuffer()
        from gui.i18n import subscribe_locale_changed

        subscribe_locale_changed(self._retranslate)

    def _retranslate(self, _locale: str = ""):
        """Update all translatable labels on this page."""
        self._title_label.setText(t("console.title"))
        self._hint_label.setText(t("console.hint"))
        self._openLogDirBtn.setText(t("console.buttons.logDir"))
        self._openLogDirBtn.setToolTip(t("console.tooltips.logDir"))
        self._clearBtn.setText(t("console.buttons.clear"))
        self._clearBtn.setToolTip(t("console.tooltips.clear"))
        self._scrollBtn.setText(t("console.buttons.bottom"))
        self._scrollBtn.setToolTip(t("console.tooltips.bottom"))

    def _pollBuffer(self):
        if self._buf is None:
            return
        items = self._buf.drain()
        if not items:
            return
        for text, stream_name in items:
            self._appendText(text, stream_name)

    def _appendText(self, text: str, stream_name: str):
        cursor = self._textEdit.textCursor()
        cursor.movePosition(QTextCursor.End)
        cursor.insertText(text, self._formatForLogText(text, stream_name))

        if self._textEdit.blockCount() > self._maxLines:
            cursor.movePosition(QTextCursor.Start)
            cursor.movePosition(
                QTextCursor.Down,
                QTextCursor.KeepAnchor,
                self._textEdit.blockCount() - self._maxLines,
            )
            cursor.removeSelectedText()

        self._textEdit.setTextCursor(cursor)
        self._textEdit.ensureCursorVisible()

    def _formatForLogText(self, text: str, stream_name: str) -> QTextCharFormat:
        fmt = QTextCharFormat()
        if "][CRITICAL][" in text or "][ERROR][" in text:
            fmt.setForeground(QColor("#ff6b6b"))
            fmt.setFontWeight(QFont.Bold)
        elif "][WARNING][" in text:
            fmt.setForeground(QColor("#facc15"))
        elif "][DEBUG][" in text:
            fmt.setForeground(QColor("#8a8a8a"))
        elif stream_name == "stderr":
            fmt.setForeground(QColor("#ff6b6b"))
        else:
            fmt.setForeground(QColor("#d4d4d4"))
        return fmt

    def _clearLog(self):
        self._textEdit.clear()

    def _openLogDir(self):
        try:
            from app.core.logging import get_log_dir

            log_dir = get_log_dir()
            log_dir.mkdir(parents=True, exist_ok=True)
            opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(log_dir)))
            if not opened:
                raise RuntimeError(f"无法打开目录：{log_dir}")
        except Exception as e:
            InfoBar.error(
                title=t("console.error.openLogDir"),
                content=str(e),
                parent=self,
                position=InfoBarPosition.TOP,
                duration=4000,
            )

    def _scrollToBottom(self):
        cursor = self._textEdit.textCursor()
        cursor.movePosition(QTextCursor.End)
        self._textEdit.setTextCursor(cursor)
        self._textEdit.ensureCursorVisible()

    def destroy(self, *args, **kwargs):
        self._timer.stop()
        if self._buf:
            sys.stdout = self._buf.stdout_stream.original
            sys.stderr = self._buf.stderr_stream.original
        super().destroy(*args, **kwargs)
