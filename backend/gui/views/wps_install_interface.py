"""Native WPS add-in installation page."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from contextlib import suppress
from dataclasses import replace

import httpx
from PySide6.QtCore import Qt, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QFontMetrics, QTextLayout, QTextOption
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QMessageBox,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    Action,
    CaptionLabel,
    FluentIcon,
    InfoBar,
    InfoBarPosition,
    PrimaryPushButton,
    PushButton,
    RoundMenu,
    SimpleCardWidget,
    SubtitleLabel,
    TableItemDelegate,
    TableWidget,
    TitleLabel,
    getFont,
    isDarkTheme,
    qconfig,
    setCustomStyleSheet,
)

from app.core.config import settings
from app.core.logging import get_logger
from gui.desktop.theme import SECONDARY_TEXT, SUCCESS_TEXT, WARNING_TEXT
from gui.i18n import subscribe_locale_changed, t
from gui.wps.addons import AddonRow, WpsAddon, published_addon
from gui.wps.macos import CONFIG_ERRORS, manage_local_addon
from gui.wps.relay import (
    DEPLOYMENT_UNAVAILABLE,
    RELAY_PROTOCOL,
    RELAY_URL,
    WpsRelay,
    WpsRelayError,
    WpsRelayUnavailableError,
)

logger = get_logger("gui.wps_install")

COLUMNS = ("name", "manage", "status")
STATUS_COLORS = {"valid": SUCCESS_TEXT, "timeout": WARNING_TEXT}

BLUE_BUTTON_STYLE = """
PrimaryPushButton { background-color: #417ff9; border: 1px solid #417ff9; color: white; border-radius: 4px; }
PrimaryPushButton:hover { background-color: #5696ff; border-color: #5696ff; }
PrimaryPushButton:pressed { background-color: #3169d9; border-color: #3169d9; }
PrimaryPushButton:disabled { background-color: #b7c9e9; border-color: #b7c9e9; color: white; }
"""

DARK_BLUE_BUTTON_STYLE = """
PrimaryPushButton { background-color: #345aa3; border: 1px solid #6487c9; color: white; border-radius: 4px; }
PrimaryPushButton:hover { background-color: #4067b1; }
PrimaryPushButton:pressed { background-color: #2c4e94; }
PrimaryPushButton:disabled { background-color: #373940; border-color: #474952; color: #aaaeb9; }
"""


def _wrap_cell(text: str, font, width: int) -> str:
    if not text:
        return text
    layout = QTextLayout(text, font)
    options = QTextOption()
    options.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
    layout.setTextOption(options)
    # QTextLayout indexes QString in UTF-16 units, including supplementary characters.
    encoded = text.encode("utf-16-le")
    lines = []
    layout.beginLayout()
    while (line := layout.createLine()).isValid():
        line.setLineWidth(max(1, width))
        start = line.textStart() * 2
        lines.append(encoded[start : start + line.textLength() * 2].decode("utf-16-le").rstrip())
    layout.endLayout()
    return "\n".join(lines)


class _AddonTableDelegate(TableItemDelegate):
    """Keep embedded buttons aligned to their full cell, with static rows."""

    def updateEditorGeometry(self, editor, option, index):  # noqa: N802
        # The Fluent delegate offsets the widget by half the height difference
        # while giving it the full row height. Use the actual cell rectangle.
        editor.setGeometry(option.rect)

    def setHoverRow(self, _row):  # noqa: N802
        super().setHoverRow(-1)

    def helpEvent(self, event, view, option, index):  # noqa: N802
        return False


class InstallInterface(QWidget):
    """Manage local WPS add-ins without an embedded browser."""

    _finished = Signal(object, str, str, object, str)
    _mac_confirmation = Signal(str)
    _mac_finished = Signal(object, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("installInterface")
        self._bundled = published_addon(settings.HOST, settings.PORT)
        self._rows = [AddonRow(self._bundled)]
        self._busy = False
        self._message_key = ""
        self._buttons: list[PrimaryPushButton] = []
        self._finished.connect(self._on_finished, Qt.QueuedConnection)
        self._mac_confirmation.connect(self._confirm_mac_operation, Qt.QueuedConnection)
        self._mac_finished.connect(self._show_rows, Qt.QueuedConnection)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(12)
        self._title = SubtitleLabel(self)
        layout.addWidget(self._title)
        self._subtitle = CaptionLabel(self)
        self._subtitle.setTextColor(*SECONDARY_TEXT)
        layout.addWidget(self._subtitle)

        card = SimpleCardWidget(self)
        self._card_layout = card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(30, 26, 30, 26)
        card_layout.setSpacing(20)

        heading = QHBoxLayout()
        self._heading = TitleLabel(card)
        heading.addWidget(self._heading, 1)
        self._refresh_button = PushButton(FluentIcon.SYNC, "", card)
        self._refresh_button.clicked.connect(self._refresh)
        heading.addWidget(self._refresh_button, alignment=Qt.AlignVCenter)
        card_layout.addLayout(heading)

        self._table = TableWidget(card)
        old_delegate = self._table.itemDelegate()
        self._table.setItemDelegate(_AddonTableDelegate(self._table))
        old_delegate.deleteLater()
        self._table.setColumnCount(len(COLUMNS))
        self._table.verticalHeader().hide()
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.setSelectionMode(QAbstractItemView.NoSelection)
        self._table.setFocusPolicy(Qt.NoFocus)
        self._table.setMouseTracking(False)
        self._table.viewport().setMouseTracking(False)
        self._table.setWordWrap(True)
        self._table.setTextElideMode(Qt.ElideNone)
        self._table.setBorderVisible(True)
        self._table.setAlternatingRowColors(False)
        self._table.horizontalHeader().setMinimumSectionSize(45)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self._table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        table_style = """
        QTableView[isBorderVisible=true] { border: 1px solid BORDER_COLOR; border-radius: 4px; }
        QTableView::item { padding-left: 8px; padding-right: 8px; }
        QTableView::item:hover, QTableView::item:selected { background: transparent; }
        QHeaderView::section:horizontal { border: none; border-bottom: 1px solid BORDER_COLOR; padding-left: 8px; }
        """
        setCustomStyleSheet(
            self._table, table_style.replace("BORDER_COLOR", "#c0c0c0"), table_style.replace("BORDER_COLOR", "#48484f")
        )
        self._row_resize_timer = QTimer(self)
        self._row_resize_timer.setSingleShot(True)
        self._row_resize_timer.timeout.connect(self._resize_rows)
        self._table.horizontalHeader().sectionResized.connect(lambda *_: self._row_resize_timer.start(0))
        card_layout.addWidget(self._table)

        self._message = CaptionLabel(card)
        self._message.setTextColor(*SECONDARY_TEXT)
        self._message.setWordWrap(True)
        self._message.hide()
        card_layout.addWidget(self._message)
        card_layout.addStretch(1)
        layout.addWidget(card, 1)

        subscribe_locale_changed(self._retranslate)
        qconfig.themeChangedFinished.connect(self._update_status_colors)
        self._retranslate()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self._refresh()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._resize_table()

    def _retranslate(self, _locale: str = ""):
        self._title.setText(t("wps.title"))
        self._subtitle.setText(t("wps.subtitle"))
        self._heading.setText(t("wps.configTitle"))
        self._refresh_button.setText(t("wps.refresh"))
        self._table.setHorizontalHeaderLabels([t(f"wps.columns.{key}") for key in COLUMNS])
        for column in (1, 2):
            self._table.horizontalHeaderItem(column).setTextAlignment(Qt.AlignCenter)
        self._render_rows()
        self._set_message(self._message_key)

    def _resize_table(self):
        if not hasattr(self, "_row_resize_timer"):
            return
        table = self._table
        compact = self.width() < 750
        margin = 16 if compact else 30
        self._card_layout.setContentsMargins(margin, 26, margin, 26)
        metrics = table.horizontalHeader().fontMetrics()
        minimums = (0, 120, 96) if compact else (0, 144, 120)
        for column, minimum in enumerate(minimums[1:], start=1):
            width = max(minimum, metrics.horizontalAdvance(t(f"wps.columns.{COLUMNS[column]}")) + 18)
            if column == 1 and self._buttons:
                width = max(width, max(button.sizeHint().width() + 14 for button in self._buttons))
            table.setColumnWidth(column, width)
        self._row_resize_timer.start(0)

    def _resize_rows(self):
        table = self._table
        for row in range(table.rowCount()):
            height = 66
            for column in range(table.columnCount()):
                item = table.item(row, column)
                if item is None:
                    continue
                text = _wrap_cell(item.data(Qt.UserRole), item.font(), table.columnWidth(column) - 22)
                item.setText(text)
                height = max(height, (text.count("\n") + 1) * QFontMetrics(item.font()).lineSpacing() + 20)
            table.setRowHeight(row, height)
        rows_height = sum(table.rowHeight(row) for row in range(table.rowCount()))
        table.setMinimumHeight(table.horizontalHeader().sizeHint().height() + 66 + 4)
        table.setMaximumHeight(table.horizontalHeader().sizeHint().height() + min(rows_height, 330) + 4)

    def _render_rows(self):
        table = self._table
        table.setRowCount(0)
        table.setRowCount(len(self._rows))
        self._buttons.clear()
        for index, row in enumerate(self._rows):
            name = QTableWidgetItem(row.addon.name)
            name.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            name.setFont(getFont(14))
            name.setFlags(Qt.ItemIsEnabled)
            name.setData(Qt.UserRole, row.addon.name)
            table.setItem(index, 0, name)

            action_cell = QWidget(table)
            cell_layout = QHBoxLayout(action_cell)
            cell_layout.setContentsMargins(7, 5, 7, 5)
            button = PrimaryPushButton(t(f"wps.actions.{row.action}"), action_cell)
            button.setFixedHeight(36)
            setCustomStyleSheet(button, BLUE_BUTTON_STYLE, DARK_BLUE_BUTTON_STYLE)
            button.clicked.connect(lambda _checked=False, addon_row=row, btn=button: self._manage(addon_row, btn))
            cell_layout.addWidget(button, alignment=Qt.AlignVCenter)
            table.setCellWidget(index, 1, action_cell)
            self._buttons.append(button)

            status = QTableWidgetItem(t(f"wps.status.{row.status}"))
            status.setFont(getFont(14))
            status.setTextAlignment(Qt.AlignCenter)
            status.setFlags(Qt.ItemIsEnabled)
            status.setData(Qt.UserRole, t(f"wps.status.{row.status}"))
            table.setItem(index, 2, status)
        self._update_status_colors()
        self._resize_table()
        self._update_controls()

    def _update_status_colors(self):
        for index, row in enumerate(self._rows):
            light, dark = STATUS_COLORS.get(row.status, SECONDARY_TEXT)
            self._table.item(index, 2).setForeground(QColor(dark if isDarkTheme() else light))

    def _update_controls(self):
        for button in self._buttons:
            button.setEnabled(not self._busy)
        self._refresh_button.setEnabled(not self._busy)

    def _set_message(self, key: str):
        self._message_key = key
        self._message.setText(t(f"wps.messages.{key}") if key else "")
        self._message.setVisible(bool(key))

    def _refresh(self):
        self._start_operation()

    def _manage(self, row: AddonRow, button: PrimaryPushButton):
        if row.action == "choose":
            menu = RoundMenu(parent=button)
            menu.addAction(
                Action(t("wps.actions.update"), triggered=lambda: self._start_operation("enable", row.addon))
            )
            menu.addAction(
                Action(t("wps.actions.disable"), triggered=lambda: self._start_operation("disable", row.installed))
            )
            menu.exec(button.mapToGlobal(button.rect().bottomLeft()))
        else:
            self._start_operation(row.action, row.installed if row.action == "disable" else row.addon)

    def _open_wps_protocol(self):
        # The WPS custom scheme contains '=' in its authority. QUrl rejects it
        # as an invalid hostname, so pass the original string to the OS handler.
        try:
            if sys.platform == "win32":
                os.startfile(RELAY_PROTOCOL)
            elif sys.platform == "darwin":
                # Older builds have no registered handler. Don't wait for a server
                # that Launch Services couldn't start.
                subprocess.run(
                    ["open", RELAY_PROTOCOL],
                    check=True,
                    timeout=3,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            else:
                subprocess.Popen(["xdg-open", RELAY_PROTOCOL], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError) as exc:
            logger.debug("WPS 本地协议无法唤起：%s", exc)
            if sys.platform == "darwin":
                raise WpsRelayUnavailableError("WPS protocol unavailable") from exc

    def _wait_for_relay(self, relay: WpsRelay):
        for _ in range(8):
            time.sleep(1)
            try:
                relay.version()
                return
            except (httpx.HTTPError, WpsRelayError):
                continue
        raise WpsRelayUnavailableError("WPS local service unavailable")

    def _ensure_relay(self, relay: WpsRelay):
        try:
            relay.version()
            return
        except (httpx.HTTPError, WpsRelayError):
            pass
        from gui.main import ensure_wps_cloud_service

        ensure_wps_cloud_service()
        try:
            relay.version()
        except (httpx.HTTPError, WpsRelayError):
            # The original publish SDK also wakes WPS using its registered URL scheme.
            self._open_wps_protocol()
            self._wait_for_relay(relay)

    def _deploy(self, relay: WpsRelay, command: str, addon: WpsAddon | None):
        self._ensure_relay(relay)
        try:
            relay.deploy(command, addon)
        except (httpx.ConnectError, httpx.ConnectTimeout, WpsRelayUnavailableError):
            # Only retry when we know WPS did not receive/accept the command.
            self._open_wps_protocol()
            self._wait_for_relay(relay)
            relay.deploy(command, addon)

    def _start_operation(self, command: str = "", addon: WpsAddon | None = None):
        if self._busy:
            return
        self._busy = True
        self._update_controls()
        waiting = "macWaiting" if sys.platform == "darwin" else "waiting"
        self._set_message(waiting if command else "checking")
        threading.Thread(target=self._run_operation, args=(command, addon), daemon=True).start()

    def _can_deploy_locally(self, command: str, addon: WpsAddon | None, error: Exception) -> bool:
        return (
            sys.platform == "darwin"
            and command in ("enable", "disable")
            and addon is not None
            and addon.key == self._bundled.key
            and addon.online
            and isinstance(error, DEPLOYMENT_UNAVAILABLE)
        )

    def _run_operation(self, command: str, addon: WpsAddon | None):
        rows, refresh_error, action_error = None, "", ""
        origin = self._bundled.url.removesuffix("/jsplugindir/")
        try:
            with httpx.Client(
                base_url=RELAY_URL,
                trust_env=False,
                headers={"Content-Type": "text/plain;charset=UTF-8", "Origin": origin},
            ) as client:
                relay = WpsRelay(client)
                if command:
                    try:
                        self._deploy(relay, command, addon)
                    except Exception as exc:
                        if self._can_deploy_locally(command, addon, exc):
                            logger.debug("WPS 安装服务不可用，等待用户确认本地配置：%s", exc)
                            self._mac_confirmation.emit(command)
                            return
                        action_error = str(exc) or type(exc).__name__
                        logger.warning("WPS 加载项操作失败（%s）：%s", command, action_error)
                try:
                    rows = relay.load_rows(self._bundled)
                except Exception as exc:
                    if sys.platform == "darwin" and not command:
                        self._run_mac_operation("")
                        return
                    refresh_error = str(exc) or type(exc).__name__
                    logger.debug("读取 WPS 加载项列表失败：%s", refresh_error)
        except Exception as exc:
            refresh_error = str(exc) or type(exc).__name__
            action_error = action_error or (refresh_error if command else "")
            logger.warning("WPS 本地服务连接失败：%s", refresh_error)
        # The application may have closed while WPS was waiting for confirmation.
        with suppress(RuntimeError):
            self._finished.emit(rows, refresh_error, command, addon, action_error)

    @Slot(str)
    def _confirm_mac_operation(self, command: str):
        install = command == "enable"
        dialog = QMessageBox(self)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.setWindowTitle(t("app.name"))
        dialog.setTextFormat(Qt.PlainText)
        dialog.setText(t("wps.mac.install" if install else "wps.mac.remove", name=self._bundled.name))
        dialog.setInformativeText(t("wps.mac.trust", url=self._bundled.url) if install else t("wps.mac.uninstall"))
        confirm = dialog.addButton(t("wps.mac.confirm" if install else "wps.actions.disable"), QMessageBox.AcceptRole)
        cancel = dialog.addButton(t("common.cancel"), QMessageBox.RejectRole)
        dialog.setDefaultButton(cancel)
        dialog.setEscapeButton(cancel)

        def finish():
            if dialog.clickedButton() == confirm:
                threading.Thread(target=self._run_mac_operation, args=(command,), daemon=True).start()
            else:
                self._busy = False
                self._update_controls()
                self._set_message("macLocal")

        dialog.finished.connect(finish)
        dialog.open()

    def _run_mac_operation(self, command: str):
        rows = None
        try:
            rows = [manage_local_addon(self._bundled, command)]
            message = "macRestart" if command else "macLocal"
        except FileNotFoundError:
            message = "macStartWps"
        except CONFIG_ERRORS as exc:
            logger.warning("无法访问 WPS 加载项配置：%s", exc)
            message = "macConfigError"
        with suppress(RuntimeError):
            self._mac_finished.emit(rows, message)

    @Slot(object, str)
    def _show_rows(self, rows, message: str):
        self._busy = False
        if rows is not None:
            self._rows = rows
        else:
            self._rows = [replace(row, status="disconnected") for row in self._rows]
        self._set_message(message)
        self._render_rows()

    @Slot(object, str, str, object, str)
    def _on_finished(self, rows, refresh_error: str, command: str, addon, action_error: str):
        self._show_rows(rows, "" if rows is not None else "disconnected")
        if not command:
            return
        if not action_error and rows is not None:
            installed = [row.installed for row in rows if row.installed]
            if command == "enable":
                complete = any(item.key == addon.key and addon.matches(item) for item in installed)
            elif command == "disable":
                complete = not any(item.key == addon.key for item in installed)
            else:
                complete = not installed
            if complete:
                InfoBar.success(t("wps.messages.success"), "", parent=self, position=InfoBarPosition.TOP, duration=3000)
                return
        InfoBar.warning(
            t("wps.messages.incomplete"),
            t("wps.messages.disconnected") if refresh_error else t("wps.messages.checkConfirmation"),
            parent=self,
            position=InfoBarPosition.TOP,
            duration=6000,
        )
