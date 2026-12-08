"""Application-modal desktop update, with a cancellable preparation phase."""

import hashlib
import shutil
import sys
import tempfile
import threading
from pathlib import Path

from PySide6.QtCore import QLockFile, Qt, QThread, Signal
from PySide6.QtWidgets import QDialog, QLabel, QProgressBar, QPushButton, QVBoxLayout

from gui.i18n import t
from gui.update.install import current_target, install
from gui.update.release import download_asset


class Cancelled(Exception):
    pass


class UpdateJob(QThread):
    phase = Signal(str)
    progress = Signal(int)

    def __init__(self, tag, parent):
        super().__init__(parent)
        self.tag = tag
        self._gate = threading.Lock()
        self._cancelled = threading.Event()
        self._installing = False
        self.success = False
        self.error = ""

    def cancel(self):
        with self._gate:
            if self._installing:
                return False
            self._cancelled.set()
            return True

    def _check_cancel(self):
        if self._cancelled.is_set():
            raise Cancelled()

    def _begin_install(self):
        with self._gate:
            self._check_cancel()
            self._installing = True
        self.phase.emit("installing")

    def run(self):
        work = None
        try:
            target = current_target()
            # Portable Windows moves files on the same volume after this process exits.
            parent = target.path.parent if target.kind == "win-portable" else None
            work = Path(tempfile.mkdtemp(prefix="wence-update-", dir=parent))
            last = -1

            def progress(value):
                nonlocal last
                if value != last:
                    last = value
                    self.progress.emit(value)

            package = download_asset(self.tag, target.asset, work, self._check_cancel, progress)
            self.phase.emit("preparing")
            handed_off = install(target, package, work, self._check_cancel, self._begin_install)
            if handed_off:
                work = None
            self.success = True
        except Cancelled:
            pass
        except Exception as exc:
            if not self._cancelled.is_set():
                self.error = str(exc)
        finally:
            if work is not None:
                shutil.rmtree(work, ignore_errors=True)


class UpdateDialog(QDialog):
    def __init__(self, tag, parent):
        super().__init__(parent)
        self._finished_update = False
        self.setWindowTitle(t("updater.title", tag=tag))
        self.setWindowFlags(Qt.Dialog | Qt.CustomizeWindowHint | Qt.WindowTitleHint)
        self.setWindowModality(Qt.ApplicationModal)
        self.setMinimumWidth(380)
        self.status = QLabel(t("updater.checking"), self)
        self.bar = QProgressBar(self)
        self.bar.setRange(0, 0)
        self.cancel_button = QPushButton(t("updater.cancel"), self)
        layout = QVBoxLayout(self)
        layout.addWidget(self.status)
        layout.addWidget(self.bar)
        layout.addWidget(self.cancel_button, alignment=Qt.AlignRight)
        self.job = UpdateJob(tag, self)
        self.job.progress.connect(self._progress)
        self.job.phase.connect(self._phase)
        self.job.finished.connect(self._finished)
        self.cancel_button.clicked.connect(self._cancel)

    def run_update(self):
        key = hashlib.sha256(str(Path(sys.executable).resolve()).encode()).hexdigest()[:24]
        lock = QLockFile(str(Path(tempfile.gettempdir()) / f"wence-update-{key}.lock"))
        lock.setStaleLockTime(0)
        if not lock.tryLock(0):
            self.job.error = t("updater.busy")
            return self.DialogCode.Rejected
        try:
            self.job.start()
            return self.exec()
        finally:
            self.job.cancel()
            self.job.wait()
            lock.unlock()

    def _progress(self, value):
        if self.cancel_button.isEnabled():
            self.bar.setRange(0, 100)
            self.bar.setValue(value)
            self.status.setText(t("updater.downloading"))

    def _phase(self, phase):
        if phase == "installing":
            self.cancel_button.setEnabled(False)
        elif not self.cancel_button.isEnabled():
            return
        self.bar.setRange(0, 0)
        self.status.setText(t("updater." + phase))

    def _cancel(self):
        if self.job.cancel():
            self.cancel_button.setEnabled(False)
            self.status.setText(t("updater.cancelling"))

    def reject(self):
        # Escape and native close shortcuts must not dismiss a running update.
        if self._finished_update:
            super().reject()

    def closeEvent(self, event):
        if not self._finished_update:
            event.ignore()
        else:
            super().closeEvent(event)

    def _finished(self):
        self._finished_update = True
        self.done(self.DialogCode.Accepted if self.job.success else self.DialogCode.Rejected)
