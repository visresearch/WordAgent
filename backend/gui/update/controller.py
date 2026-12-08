"""Shared update state for the desktop home and settings pages."""

from PySide6.QtCore import QObject, QTimer, Signal, Slot
from PySide6.QtWidgets import QApplication
from qfluentwidgets import InfoBar

from app.core.logging import get_logger
from gui.i18n import t
from gui.update import release
from gui.update.dialog import UpdateDialog

logger = get_logger(__name__)


class UpdateController(QObject):
    stateChanged = Signal()
    checkFinished = Signal(dict)
    updateActiveChanged = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.current_version = release.read_local_version()
        self.result = None
        self.checking = False
        self.install_error = ""
        self.checkFinished.connect(self._checked)
        QTimer.singleShot(0, self.check)

    @property
    def available_tag(self):
        if self.result and self.result.get("ok"):
            tag = self.result["latest_tag"]
            if release.has_newer_version(self.current_version, tag):
                return tag
        return None

    def check(self):
        if self.checking:
            return
        self.checking = True
        self.install_error = ""
        self.result = None
        self.stateChanged.emit()
        release.check_latest_release_async(self.checkFinished.emit)

    @Slot(dict)
    def _checked(self, result):
        self.checking = False
        self.result = result
        if not result.get("ok"):
            logger.warning("Desktop update check failed: %s", result.get("error", ""))
        self.stateChanged.emit()

    def install_available(self, parent):
        tag = self.available_tag
        if not tag:
            return
        dialog = UpdateDialog(tag, parent.window())
        self.updateActiveChanged.emit(True)
        try:
            result = dialog.run_update()
        finally:
            self.updateActiveChanged.emit(False)
        if result == dialog.DialogCode.Accepted:
            QApplication.instance().exit(0)
        elif dialog.job.error:
            self.install_error = dialog.job.error
            self.stateChanged.emit()
            InfoBar.error(title=t("updater.failed"), content=self.install_error, parent=parent, duration=8000)
        dialog.deleteLater()
