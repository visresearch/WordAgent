"""MS Office 加载项安装界面"""

import asyncio
import os
import sys
import threading
import webbrowser
from contextlib import suppress
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal, Slot
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    CardWidget,
    InfoBar,
    InfoBarPosition,
    PushButton,
    SubtitleLabel,
    isDarkTheme,
    qconfig,
)

from app.core.config import get_wence_data_dir
from app.core.logging import get_logger
from app.services.integrations.office_certificates import ensure_localhost_cert
from gui.desktop.macos_certificates import check_word_certificate
from gui.desktop.theme import ERROR_TEXT, SECONDARY_TEXT, SUCCESS_TEXT, WARNING_TEXT
from gui.i18n import t

logger = get_logger("gui.office_install")


def _get_runtime_base() -> Path:
    """获取 backend 运行时基础目录（兼容 PyInstaller）。"""
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parents[2]


def _get_workspace_base() -> Path:
    """获取工作区根目录。"""
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS)
    return _get_runtime_base().parent


def _get_resource_manifest() -> Path | None:
    """获取 gui/resources 下的 manifest.xml。"""
    base = _get_runtime_base()
    if getattr(sys, "frozen", False):
        candidates = [
            base / "resources" / "manifest.xml",
            base / "gui" / "resources" / "manifest.xml",
            base / "manifest.xml",
        ]
    else:
        candidates = [
            base / "gui" / "resources" / "manifest.xml",
            base / "resources" / "manifest.xml",
        ]

    for path in candidates:
        if path.exists():
            return path
    return None


def _get_frontend_dist_dir() -> Path | None:
    """获取 microsoft_word_plugin 的 dist 目录。"""
    base = _get_workspace_base()
    if getattr(sys, "frozen", False):
        candidates = [
            base / "msoffice",
            base / "frontend" / "microsoft_word_plugin" / "dist",
        ]
    else:
        candidates = [base / "frontend" / "microsoft_word_plugin" / "dist"]

    for path in candidates:
        if path.exists():
            return path
    return None


def _get_persistent_cert_dir() -> Path:
    """获取可持久化证书目录。"""
    return get_wence_data_dir() / "certs"


def _get_cert_paths() -> tuple[Path, Path]:
    return ensure_localhost_cert(_get_persistent_cert_dir(), macos=sys.platform == "darwin")


class OfficeInstallInterface(QWidget):
    """MS Office 加载项安装管理界面"""

    _service_finished = Signal(object, bool, object)
    _certificate_finished = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("officeInstallInterface")

        self._host = "localhost"
        self._port = 3000
        self._server = None
        self._busy = False
        self._ready_retries = 0
        self._service_finished.connect(self._service_result)
        self._certificate_finished.connect(self._certificate_result)
        self._cert_state = ""
        self._cert_paths: tuple[Path, Path] | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(12)

        self._title_label = SubtitleLabel(t("office.title"), self)
        layout.addWidget(self._title_label)

        self._subtitle_label = CaptionLabel(t("office.subtitle"), self)
        self._subtitle_label.setTextColor(*SECONDARY_TEXT)
        layout.addWidget(self._subtitle_label)

        card = CardWidget(self)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(20, 16, 20, 16)
        card_layout.setSpacing(12)

        self._usage_label = BodyLabel(card)
        self._usage_label.setTextFormat(Qt.RichText)
        self._usage_label.setTextInteractionFlags(Qt.TextBrowserInteraction)
        self._usage_label.setOpenExternalLinks(True)
        self._usage_label.setWordWrap(True)
        self._update_usage_text()
        qconfig.themeChangedFinished.connect(self._update_usage_text)
        card_layout.addWidget(self._usage_label)

        self._service_status_label = BodyLabel("", card)
        card_layout.addWidget(self._service_status_label)

        self._cert_label = BodyLabel("", card)
        self._cert_label.setTextFormat(Qt.PlainText)
        self._cert_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._cert_label.setWordWrap(True)
        card_layout.addWidget(self._cert_label)

        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(12)

        self._download_btn = PushButton(t("office.buttons.download"), card)
        self._download_btn.clicked.connect(self._on_download_manifest)
        btn_layout.addWidget(self._download_btn)

        self._start_btn = PushButton(t("office.buttons.start"), card)
        self._start_btn.clicked.connect(self._on_start_service)
        btn_layout.addWidget(self._start_btn)

        self._install_cert_btn = PushButton(t("office.buttons.installCert"), card)
        self._install_cert_btn.clicked.connect(self._on_install_cert)
        btn_layout.addWidget(self._install_cert_btn)

        self._open_browser_btn = PushButton(t("office.buttons.openBrowser"), card)
        self._open_browser_btn.clicked.connect(self._on_open_browser)
        btn_layout.addWidget(self._open_browser_btn)

        self._stop_btn = PushButton(t("office.buttons.stop"), card)
        self._stop_btn.clicked.connect(self._on_stop_service)
        btn_layout.addWidget(self._stop_btn)

        btn_layout.addStretch()
        card_layout.addLayout(btn_layout)

        layout.addWidget(card)
        layout.addStretch()

        self._update_service_status()
        from gui.i18n import subscribe_locale_changed

        subscribe_locale_changed(self._retranslate)
        QTimer.singleShot(0, self._on_start_service)

    def _update_usage_text(self):
        link_color = "#93baff" if isDarkTheme() else "#2563eb"
        usage = "office.mac.usage" if sys.platform == "darwin" else "office.usage"
        self._usage_label.setText(f"<style>a {{ color: {link_color}; }}</style>" + t(usage))

    def _update_service_status(self):
        self._install_cert_btn.setEnabled(not self._busy or sys.platform != "darwin")
        self._cert_label.setVisible(bool(self._cert_state))
        if self._cert_state:
            path = _get_persistent_cert_dir() / "localhost.crt"
            self._cert_label.setText(t(f"office.mac.{self._cert_state}", path=path))
            color = {"trusted": SUCCESS_TEXT, "failed": ERROR_TEXT, "untrusted": WARNING_TEXT}
            self._cert_label.setTextColor(*color.get(self._cert_state, SECONDARY_TEXT))
        running = self._server is not None
        if running:
            self._service_status_label.setText(t("office.status.running", host=self._host, port=self._port))
            self._service_status_label.setTextColor(*SUCCESS_TEXT)
            self._start_btn.setEnabled(False)
            self._open_browser_btn.setEnabled(True)
            self._stop_btn.setEnabled(not self._busy)
        else:
            self._service_status_label.setText(t("office.status.stopped"))
            self._service_status_label.setTextColor(*WARNING_TEXT)
            self._start_btn.setEnabled(not self._busy)
            self._open_browser_btn.setEnabled(False)
            self._stop_btn.setEnabled(False)

    def _on_download_manifest(self):
        src_manifest = _get_resource_manifest()
        if not src_manifest:
            InfoBar.error(
                title=t("office.infobar.downloadFailed.title"),
                content=t("office.infobar.downloadFailed.contentMissing"),
                parent=self,
                position=InfoBarPosition.TOP,
                duration=3500,
            )
            return

        default_path = str(Path.home() / "Desktop" / "manifest.xml")
        save_path, _ = QFileDialog.getSaveFileName(
            self,
            t("office.dialog.saveManifest"),
            default_path,
            t("office.dialog.xmlFilter"),
        )
        if not save_path:
            return

        try:
            Path(save_path).write_bytes(src_manifest.read_bytes())
            InfoBar.success(
                title=t("office.infobar.downloadSuccess.title"),
                content=t("office.infobar.downloadSuccess.content", path=save_path),
                parent=self,
                position=InfoBarPosition.TOP,
                duration=3500,
            )
        except Exception as e:
            InfoBar.error(
                title="下载失败",
                content=str(e),
                parent=self,
                position=InfoBarPosition.TOP,
                duration=5000,
            )

    def _on_open_browser(self):
        """用系统浏览器检查加载项页面。"""
        url = f"https://{self._host}:{self._port}/taskpane.html"
        try:
            webbrowser.open(url)
            InfoBar.info(
                title=t("office.infobar.openBrowser.title"),
                content="",
                parent=self,
                position=InfoBarPosition.TOP,
                duration=4000,
            )
        except Exception as e:
            InfoBar.error(
                title=t("office.infobar.openBrowserFailed.title"),
                content=str(e),
                parent=self,
                position=InfoBarPosition.TOP,
                duration=4000,
            )

    def _on_install_cert(self):
        """Mac 通过登录钥匙串授权，其他平台沿用文件安装向导。"""
        if sys.platform == "darwin":
            if not self._busy:
                self._start_certificate_check(install=True)
            return
        try:
            cert_file, _ = _get_cert_paths()

            if sys.platform.startswith("win"):
                os.startfile(str(cert_file))
            else:
                webbrowser.open(cert_file.as_uri())

            InfoBar.info(
                title=t("office.infobar.certOpened.title"),
                content=t("office.infobar.certOpened.content"),
                parent=self,
                position=InfoBarPosition.TOP,
                duration=5000,
            )
        except Exception as e:
            InfoBar.error(
                title=t("office.infobar.certFailed.title", path=_get_persistent_cert_dir() / "localhost.crt"),
                content=str(e),
                parent=self,
                position=InfoBarPosition.TOP,
                duration=5000,
            )

    def _start_certificate_check(self, *, install: bool):
        self._busy = True
        self._cert_state = "installing" if install else "checking"
        self._update_service_status()
        # 运行期间始终核对启动时使用的证书，禁止在授权过程中静默换证。
        port = self._port if self._server is not None else None
        active_paths = self._cert_paths if port is not None else None

        def run():
            try:
                cert, key = active_paths or _get_cert_paths()
                trusted = check_word_certificate(cert, key, port=port, install=install)
                state = "trusted" if trusted else ("failed" if install else "untrusted")
            except Exception as exc:
                logger.warning("Word macOS 证书操作未完成：%s %s", exc, getattr(exc, "stderr", "") or "")
                state = "failed"
            with suppress(RuntimeError):  # 用户等待系统授权时可能关闭窗口
                self._certificate_finished.emit(state)

        threading.Thread(target=run, name="word-keychain", daemon=True).start()

    @Slot(str)
    def _certificate_result(self, state: str):
        self._cert_state = state
        self._busy = False
        self._update_service_status()

    def _on_start_service(self):
        if self._server is not None or self._busy:
            return
        self._busy = True
        self._cert_state = ""
        self._ready_retries = 0
        self._update_service_status()
        self._start_when_ready()

    def _start_when_ready(self):
        try:
            from app.main import app

            server = getattr(app.state, "office_server", None)
            if server is None:
                if self._ready_retries >= 150:
                    raise RuntimeError(t("office.infobar.startFailed.apiNotReady"))
                self._ready_retries += 1
                QTimer.singleShot(200, self._start_when_ready)
                return
            dist_dir = _get_frontend_dist_dir()
            if not dist_dir:
                raise FileNotFoundError(t("office.infobar.startFailed.contentMissingDist"))
            cert, key = _get_cert_paths()
            self._cert_paths = (cert, key)
            self._schedule(server, True, server.start(dist_dir, cert, key, self._port))
        except Exception as exc:
            self._service_result(None, True, exc)

    def _on_stop_service(self):
        if self._server is None or self._busy:
            return
        self._busy = True
        self._update_service_status()
        self._schedule(self._server, False, self._server.stop())

    def _schedule(self, server, starting, operation):
        try:
            future = asyncio.run_coroutine_threadsafe(operation, server.loop)
        except RuntimeError as exc:
            operation.close()
            self._service_result(server, starting, exc)
            return

        def finished(result):
            if not result.cancelled():
                self._service_finished.emit(server, starting, result.exception())

        future.add_done_callback(finished)

    @Slot(object, bool, object)
    def _service_result(self, server, starting, error):
        self._busy = False
        if error is None:
            self._server = server if starting else None
            if starting and sys.platform == "darwin":
                self._start_certificate_check(install=False)
            key = "office.infobar.startSuccess" if starting else "office.infobar.stopped"
            InfoBar.success(
                title=t(f"{key}.title"),
                content=t(f"{key}.content", host=self._host, port=self._port),
                parent=self,
                position=InfoBarPosition.TOP,
                duration=3000,
            )
        else:
            logger.error("Office HTTPS service: %s", error)
            InfoBar.error(
                title=t("office.infobar.startFailed.title" if starting else "office.infobar.stopFailed.title"),
                content=str(error),
                parent=self,
                position=InfoBarPosition.TOP,
                duration=5000,
            )
        self._update_service_status()

    def _retranslate(self, _locale: str = ""):
        """Update all translatable labels on this page."""
        self._title_label.setText(t("office.title"))
        self._subtitle_label.setText(t("office.subtitle"))
        self._update_usage_text()
        self._download_btn.setText(t("office.buttons.download"))
        self._start_btn.setText(t("office.buttons.start"))
        self._install_cert_btn.setText(t("office.buttons.installCert"))
        self._open_browser_btn.setText(t("office.buttons.openBrowser"))
        self._stop_btn.setText(t("office.buttons.stop"))
        self._update_service_status()

    def closeEvent(self, event):  # noqa: N802 - Qt override
        if self._server is not None and not self._busy and self._server.loop.is_running():
            asyncio.run_coroutine_threadsafe(self._server.stop(), self._server.loop)
        super().closeEvent(event)
