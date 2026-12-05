"""Native WPS add-in installation page and local WPS relay client."""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import threading
import time
from contextlib import suppress
from dataclasses import dataclass, replace
from xml.etree import ElementTree

import httpx
from PySide6.QtCore import Qt, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QFontMetrics, QTextLayout, QTextOption
from PySide6.QtWidgets import QAbstractItemView, QHBoxLayout, QHeaderView, QTableWidgetItem, QVBoxLayout, QWidget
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
from gui.i18n import subscribe_locale_changed, t
from gui.preferences import SECONDARY_TEXT, SUCCESS_TEXT, WARNING_TEXT

logger = get_logger("gui.wps_install")

RELAY_URL = "http://127.0.0.1:58890"
RELAY_PROTOCOL = "ksoWPSCloudSvr://start=RelayHttpServer"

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


class WpsRelayError(Exception):
    """The WPS relay returned an invalid response or rejected an operation."""


class WpsRelayUnavailableError(WpsRelayError):
    """The relay reports that its subserver has not started yet."""


@dataclass(frozen=True)
class WpsAddon:
    name: str
    addon_type: str
    url: str
    online: bool = True
    version: str = ""
    custom_domain: str = ""

    @property
    def key(self) -> tuple[str, str]:
        return self.name, self.addon_type

    @classmethod
    def from_config(cls, config: dict) -> WpsAddon:
        return cls(
            name=str(config.get("name") or ""),
            addon_type=str(config.get("addonType") or "wps"),
            url=str(config.get("url") or ""),
            online=str(config.get("online", "true")).lower() != "false",
            version=str(config.get("version") or ""),
            custom_domain=str(config.get("customDomain") or ""),
        )

    def matches(self, other: WpsAddon) -> bool:
        return (
            self.online == other.online
            and self.url == other.url
            and (self.online or self.version == other.version)
        )

    def deployment(self, command: str) -> dict:
        data = {
            "cmd": command,
            "name": self.name,
            "url": self.url,
            "addonType": self.addon_type,
            "online": "true" if self.online else "false",
        }
        if self.version:
            data["version"] = self.version
        if self.custom_domain:
            data["customDomain"] = self.custom_domain
        return data


@dataclass(frozen=True)
class AddonRow:
    addon: WpsAddon
    installed: WpsAddon | None = None
    status: str = "checking"

    @property
    def action(self) -> str:
        if self.installed is None:
            return "enable"
        return "disable" if self.addon.matches(self.installed) else "choose"


def merge_addons(bundled: WpsAddon, installed: list[WpsAddon]) -> list[AddonRow]:
    local = {addon.key: addon for addon in installed}
    bundled_local = local.pop(bundled.key, None)
    # Keep the currently published URL visible when an older configuration exists.
    if bundled_local:
        bundled = replace(bundled, custom_domain=bundled_local.custom_domain)
    return [AddonRow(bundled, bundled_local), *(AddonRow(addon, addon) for addon in local.values())]


class WpsRelay:
    """The same single-user publish protocol used by the old publish.html."""

    def __init__(self, client: httpx.Client):
        self.client = client

    def _post(self, endpoint: str, payload: bytes = b"", *, timeout=3) -> httpx.Response:
        response = self.client.post(endpoint, content=payload, timeout=timeout)
        if response.status_code != 200:
            if "Subserver not available." in response.text:
                raise WpsRelayUnavailableError(response.text[:160])
            raise WpsRelayError(f"HTTP {response.status_code}: {response.text[:160]}")
        return response

    @staticmethod
    def _encode(data: dict) -> bytes:
        # WPS expects a base64-encoded UTF-8 JSON string, as sent by the publish SDK.
        return base64.b64encode(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

    def version(self) -> str:
        version = self._post("/version", b"{}").text.strip()
        if not version or not version[0].isdigit():
            raise WpsRelayError(version or "Empty WPS relay version")
        return version

    def list_addons(self) -> list[WpsAddon]:
        response = self._post("/publishlist")
        if not response.text.strip():
            return []
        result = response.json()
        if result is None:
            return []
        if not isinstance(result, list):
            raise WpsRelayError("Invalid WPS add-in list")
        return [
            WpsAddon.from_config(item)
            for item in result
            if isinstance(item, dict) and item.get("name") and str(item.get("enable", "true")).lower() != "false"
        ]

    def verify(self, addon: WpsAddon) -> str:
        if not addon.url:
            return "invalid"
        url = addon.url.rstrip("/") + "/ribbon.xml" if addon.online else addon.url
        data = self._encode({"method": "get", "url": url, "data": ""})
        try:
            content = self._post("/redirect/runParams", data, timeout=5).content
        except httpx.TimeoutException:
            return "timeout"
        except (httpx.HTTPError, WpsRelayError):
            return "invalid"
        if not addon.online:
            return "valid" if content.startswith(b"7z") else "invalid"
        try:
            root = ElementTree.fromstring(content)
        except ElementTree.ParseError:
            return "invalid"
        return "valid" if root.tag.rsplit("}", 1)[-1] == "customUI" else "invalid"

    def load_rows(self, bundled: WpsAddon) -> list[AddonRow]:
        self.version()
        rows = merge_addons(bundled, self.list_addons())
        return [replace(row, status=self.verify(row.addon)) for row in rows]

    def deploy(self, command: str, addon: WpsAddon | None = None) -> None:
        data = addon.deployment(command) if addon is not None else {"cmd": command}
        # WPS owns the trust/install dialog; its response can wait for the user.
        # A read timeout must not automatically resend a deployment command.
        response = self._post("/deployaddons/runParams", self._encode(data), timeout=httpx.Timeout(180, connect=3))
        if response.text.strip() not in ("OK", ""):
            raise WpsRelayError(response.text[:160])


def _published_addon() -> WpsAddon:
    host = settings.HOST
    if host in ("0.0.0.0", "::", "localhost"):
        host = "::1" if host == "::" else "127.0.0.1"
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    return WpsAddon("wence_word_plugin", "wps", f"http://{host}:{settings.PORT}/jsplugindir/")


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

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("installInterface")
        self._bundled = _published_addon()
        self._rows = [AddonRow(self._bundled)]
        self._busy = False
        self._message_key = ""
        self._buttons: list[PrimaryPushButton] = []
        self._finished.connect(self._on_finished, Qt.QueuedConnection)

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
        setCustomStyleSheet(self._table, table_style.replace("BORDER_COLOR", "#c0c0c0"),
                            table_style.replace("BORDER_COLOR", "#48484f"))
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
            menu.addAction(Action(t("wps.actions.update"), triggered=lambda: self._start_operation("enable", row.addon)))
            menu.addAction(Action(t("wps.actions.disable"), triggered=lambda: self._start_operation("disable", row.installed)))
            menu.exec(button.mapToGlobal(button.rect().bottomLeft()))
        else:
            self._start_operation(row.action, row.installed if row.action == "disable" else row.addon)

    def _open_wps_protocol(self):
        # The WPS custom scheme contains '=' in its authority. QUrl rejects it
        # as an invalid hostname, so pass the original string to the OS handler.
        try:
            if sys.platform == "win32":
                os.startfile(RELAY_PROTOCOL)
            else:
                opener = "open" if sys.platform == "darwin" else "xdg-open"
                subprocess.Popen([opener, RELAY_PROTOCOL], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc:
            logger.debug("WPS relay protocol handler unavailable: %s", exc)

    def _wait_for_relay(self, relay: WpsRelay):
        for _ in range(8):
            time.sleep(1)
            try:
                relay.version()
                return
            except (httpx.HTTPError, WpsRelayError):
                continue
        raise WpsRelayError("WPS local service unavailable")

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
        self._set_message("waiting" if command else "checking")
        threading.Thread(target=self._run_operation, args=(command, addon), daemon=True).start()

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
                        action_error = str(exc) or type(exc).__name__
                        logger.warning("WPS add-in %s: %s", command, action_error)
                try:
                    rows = relay.load_rows(self._bundled)
                except Exception as exc:
                    refresh_error = str(exc) or type(exc).__name__
                    logger.debug("Cannot read WPS add-ins: %s", refresh_error)
        except Exception as exc:
            refresh_error = str(exc) or type(exc).__name__
            action_error = action_error or (refresh_error if command else "")
            logger.warning("WPS relay client failure: %s", refresh_error)
        # The application may have closed while WPS was waiting for confirmation.
        with suppress(RuntimeError):
            self._finished.emit(rows, refresh_error, command, addon, action_error)

    @Slot(object, str, str, object, str)
    def _on_finished(self, rows, refresh_error: str, command: str, addon, action_error: str):
        self._busy = False
        if rows is not None:
            self._rows = rows
            self._set_message("")
        else:
            self._rows = [replace(row, status="disconnected") for row in self._rows]
            self._set_message("disconnected")
        self._render_rows()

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
