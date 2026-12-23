"""MS Office 加载项安装界面"""

import asyncio
import datetime
import os
import sys
import webbrowser
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal, Slot
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QFileDialog
from qfluentwidgets import (
    SubtitleLabel,
    CaptionLabel,
    CardWidget,
    PushButton,
    BodyLabel,
    InfoBar,
    InfoBarPosition,
    isDarkTheme,
    qconfig,
)
from gui.desktop.theme import SECONDARY_TEXT, SUCCESS_TEXT, WARNING_TEXT
from gui.i18n import t

from app.core.config import get_wence_data_dir
from app.core.logging import get_logger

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


def _generate_localhost_cert(target_dir: Path) -> tuple[Path, Path]:
    """生成自签名 localhost 证书和私钥。"""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    target_dir.mkdir(parents=True, exist_ok=True)
    cert_file = target_dir / "localhost.crt"
    key_file = target_dir / "localhost-key.pem"

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "WenCe AI"),
            x509.NameAttribute(NameOID.COMMON_NAME, "localhost"),
        ]
    )

    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(datetime.datetime.now(datetime.UTC))
        .not_valid_after(datetime.datetime.now(datetime.UTC) + datetime.timedelta(days=365))
        .add_extension(
            x509.SubjectAlternativeName(
                [
                    x509.DNSName("localhost"),
                ]
            ),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )

    key_file.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return cert_file, key_file


def _get_cert_paths() -> tuple[Path, Path]:
    """获取 HTTPS 证书路径。优先复用，缺失时自动生成。"""
    persistent_dir = _get_persistent_cert_dir()
    cert_file = persistent_dir / "localhost.crt"
    key_file = persistent_dir / "localhost-key.pem"
    if cert_file.exists() and key_file.exists():
        return cert_file, key_file

    try:
        return _generate_localhost_cert(persistent_dir)
    except Exception as e:
        raise FileNotFoundError(
            f"未找到可用 localhost 证书，且自动生成失败：{e}。请检查 wence_data/certs 目录权限。"
        ) from e


class OfficeInstallInterface(QWidget):
    """MS Office 加载项安装管理界面"""

    _service_finished = Signal(object, bool, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("officeInstallInterface")

        self._host = "localhost"
        self._port = 3000
        self._server = None
        self._busy = False
        self._ready_retries = 0
        self._service_finished.connect(self._service_result)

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
        self._usage_label.setText(f"<style>a {{ color: {link_color}; }}</style>" + t("office.usage"))

    def _update_service_status(self):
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
        """用系统浏览器打开服务地址，让用户接受自签名证书。"""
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
        """打开 .crt 文件，让用户在系统证书界面手动安装。"""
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
                title=t("office.infobar.certFailed.title"),
                content=str(e),
                parent=self,
                position=InfoBarPosition.TOP,
                duration=5000,
            )

    def _on_start_service(self):
        if self._server is not None or self._busy:
            return
        self._busy = True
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

    def closeEvent(self, event):
        if self._server is not None and not self._busy and self._server.loop.is_running():
            asyncio.run_coroutine_threadsafe(self._server.stop(), self._server.loop)
        super().closeEvent(event)
