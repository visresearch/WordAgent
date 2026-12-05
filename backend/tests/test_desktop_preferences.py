"""Desktop preferences survive relaunch and drive the native login entry."""

import os
import plistlib
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QSettings, Qt
from PySide6.QtWidgets import QApplication
from qfluentwidgets import isDarkTheme, setTheme, theme

from gui import autostart
from gui.preferences import DesktopPreferences


def test_theme_and_window_preferences(tmp_path):
    app = QApplication.instance() or QApplication([])
    original = theme()
    path = str(tmp_path / "preferences.ini")
    prefs = DesktopPreferences(store=QSettings(path, QSettings.IniFormat))
    try:
        assert prefs.mode == "system" and prefs.close_to_tray
        app.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Dark)
        assert isDarkTheme()
        app.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Light)
        assert not isDarkTheme()
        prefs.set_mode("dark")
        app.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Light)
        assert isDarkTheme()
        prefs.set_close_to_tray(False)

        prefs.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        prefs = DesktopPreferences(store=QSettings(path, QSettings.IniFormat))
        assert prefs.mode == "dark" and isDarkTheme()
        assert not prefs.close_to_tray
        prefs.set_mode("light")
        assert not isDarkTheme()
    finally:
        prefs.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.styleHints().unsetColorScheme()
        setTheme(original)


@pytest.mark.parametrize("platform", ["linux", "darwin"])
def test_login_item_uses_the_full_application_launcher(monkeypatch, tmp_path, platform):
    args = [str(tmp_path / "venv with space/python"), str(tmp_path / "WenCe 100%/main.py")]
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(autostart.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(autostart, "_command", lambda: args)
    monkeypatch.setattr(sys, "platform", platform)
    assert not autostart.is_enabled()
    autostart.set_enabled(True)
    assert autostart.is_enabled()
    if platform == "linux":
        entry = tmp_path / "autostart/wence-ai.desktop"
        content = entry.read_text()
        assert f'Exec="{args[0]}" "{args[1].replace("%", "%%")}"' in content
        entry.write_text(content + "Hidden=true\n")
        assert not autostart.is_enabled()
    else:
        entry = tmp_path / "Library/LaunchAgents/ai.wence.WordAgent.plist"
        job = plistlib.loads(entry.read_bytes())
        assert job["ProgramArguments"] == args and job["RunAtLoad"]
    autostart.set_enabled(False)
    assert not entry.exists() and not autostart.is_enabled()
