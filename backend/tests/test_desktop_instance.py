"""Exercise real local IPC without interacting with the user's desktop process."""

import os
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QApplication, QDialog

from gui.desktop.instance import DesktopInstance
from gui.desktop.preferences import DesktopPreferences
from gui.views import main_window


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def launch(directory, code):
    return subprocess.run(
        [sys.executable, "-c", code, str(directory)],
        cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "TMPDIR": str(directory)},
        check=True,
        timeout=15,
    )


def test_duplicate_launch_notifies_owner_before_services_start(app, tmp_path):
    first = DesktopInstance(tmp_path)
    assert first.acquire_or_notify()
    spy = QSignalSpy(first.activation_requested)
    try:
        # The first process is still starting up, with no Qt event loop running yet.
        launch(
            tmp_path,
            """
import sys
from pathlib import Path
from gui import main
from gui.desktop.instance import DesktopInstance

def unexpected():
    raise AssertionError("duplicate started a service")

main.DesktopInstance = lambda: DesktopInstance(Path(sys.argv[1]))
main.ensure_wps_cloud_service = unexpected
main.start_gui(start_services=unexpected)
""",
        )
        assert spy.count() or spy.wait(3000)
        assert spy.count() == 1
        another = DesktopInstance(tmp_path)
        assert not another.acquire_or_notify()
        assert spy.count() == 2 or spy.wait(3000)
    finally:
        first.close()

    # Auto-update restarts the application immediately after the old process exits.
    assert another.acquire_or_notify()
    another.close()


def test_crash_does_not_block_relaunch(app, tmp_path):
    launch(
        tmp_path,
        """
import os, sys
from pathlib import Path
from PySide6.QtWidgets import QApplication
from gui.desktop.instance import DesktopInstance

app = QApplication([])
instance = DesktopInstance(Path(sys.argv[1]))
assert instance.acquire_or_notify()
os._exit(0)
""",
    )
    replacement = DesktopInstance(tmp_path)
    assert replacement.acquire_or_notify()
    replacement.close()


def test_restore_existing_window_and_modal(app, tmp_path, monkeypatch):
    store = QSettings(str(tmp_path / "preferences.ini"), QSettings.IniFormat)
    monkeypatch.setattr(main_window, "DesktopPreferences", lambda parent: DesktopPreferences(parent, store))
    monkeypatch.setattr(main_window.UpdateController, "check", lambda self: None)
    monkeypatch.setattr(main_window.OfficeInstallInterface, "_on_start_service", lambda self: None)
    window = main_window.MainWindow()
    try:
        window.show()
        window.set_tray_available(True)
        window._nav.widget("settingsInterface").clicked.emit(True)
        window.close()
        assert window.isHidden()
        window.on_application_state_changed(Qt.ApplicationInactive)
        assert window.isHidden()
        window.on_application_state_changed(Qt.ApplicationActive)
        assert window.isVisible()
        assert window._stack.currentWidget() is window._settingsInterface

        window.setWindowState(Qt.WindowMaximized | Qt.WindowMinimized)
        window.show_from_tray()
        assert not window.isMinimized() and window.isMaximized()

        dialog = QDialog(window)
        dialog.open()
        activated = []
        monkeypatch.setattr(dialog, "activateWindow", lambda: activated.append(True))
        window.show_from_tray()
        assert activated and QApplication.activeModalWidget() is dialog
        dialog.reject()
    finally:
        window.set_tray_available(False)
        window.close()
        window.deleteLater()
