"""Keep one desktop process per user and forward subsequent launches to it."""

import ctypes
import hashlib
import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import QLockFile, QObject, QStandardPaths, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


class DesktopInstance(QObject):
    activation_requested = Signal()

    def __init__(self, directory: Path | None = None):
        super().__init__()
        if directory is None:
            directory = Path(QStandardPaths.writableLocation(QStandardPaths.GenericConfigLocation)) / "WenCeAI"
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        # Independent of the executable path, version, API port and working directory.
        key = hashlib.sha256(os.fsencode(directory)).hexdigest()[:16]
        # Windows uses a named pipe. Unix needs a short absolute socket path:
        # desktop launchers and terminals may have different TMPDIR settings.
        name = f"wence-ai-{key}"
        self._name = name if sys.platform == "win32" else f"/tmp/{name}"
        self._lock = QLockFile(str(directory / "desktop.lock"))
        self._lock.setStaleLockTime(0)
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.UserAccessOption)
        self._server.newConnection.connect(self._on_connection)

    def acquire_or_notify(self) -> bool:
        """Only the lock owner may start services or remove a stale socket."""
        deadline = time.monotonic() + 2
        while not self._lock.tryLock(0):
            if self._lock.error() != QLockFile.LockFailedError:
                raise OSError(f"Cannot lock the WenCe AI desktop: {self._lock.error()}")
            if sys.platform == "win32":
                # The process launched by the user may grant the existing window focus.
                owner = self._lock.getLockInfo()
                if owner and owner[0] > 0:
                    ctypes.windll.user32.AllowSetForegroundWindow(owner[0])
            peer = QLocalSocket()
            peer.connectToServer(self._name)
            if peer.waitForConnected(100):
                peer.disconnectFromServer()
                return False
            # A simultaneous launch can hold the lock just before listen().
            if time.monotonic() >= deadline:
                raise TimeoutError("The running WenCe AI desktop did not accept activation")
            time.sleep(0.05)

        QLocalServer.removeServer(self._name)
        if not self._server.listen(self._name):
            self._lock.unlock()
            raise OSError(self._server.errorString())
        return True

    def _on_connection(self):
        # Connecting is the entire protocol. No input or external command is executed.
        while self._server.hasPendingConnections():
            peer = self._server.nextPendingConnection()
            peer.close()
            peer.deleteLater()
        self.activation_requested.emit()

    def close(self):
        self._server.close()
        self._lock.unlock()
