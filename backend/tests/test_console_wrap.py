"""The Qt console reflows log lines without changing their contents."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from gui.views.console_interface import ConsoleInterface


def test_long_log_reflows_on_resize():
    app = QApplication.instance() or QApplication([])
    console = ConsoleInterface()
    console._timer.stop()
    try:
        console.resize(610, 460)
        console.show()
        edit = console._textEdit
        line = "[WARNING][System] https://example.org/" + "abCD23" * 56 + "连接超时"
        console._appendText(line, "stderr")
        app.processEvents()
        assert edit.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        wrapped = edit.document().firstBlock().layout().lineCount()
        console.resize(1180, 460)
        app.processEvents()
        assert 1 < edit.document().firstBlock().layout().lineCount() < wrapped
        assert not edit.horizontalScrollBar().isVisible()
        assert edit.horizontalScrollBar().maximum() == 0
        assert edit.toPlainText() == line

        edit.setMaximumBlockCount(2)
        console._appendText("\nsecond\nthird", "stdout")
        assert edit.toPlainText() == "second\nthird"
    finally:
        console.close()
        console.deleteLater()
        app.processEvents()
