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


def test_sidebar_and_svg_icons_follow_the_active_theme(monkeypatch, tmp_path):
    from gui.views import main_window

    app = QApplication.instance() or QApplication([])
    original = theme()
    store = QSettings(str(tmp_path / "desktop.ini"), QSettings.IniFormat)
    store.setValue("desktop/appearance", "dark")
    monkeypatch.setattr(main_window, "DesktopPreferences", lambda parent: DesktopPreferences(parent, store))
    monkeypatch.setattr(main_window.HomeInterface, "_check_latest_release_async", lambda self: None)
    monkeypatch.setattr(main_window.OfficeInstallInterface, "_on_start_service", lambda self: None)
    window = main_window.MainWindow()
    try:
        window.show()
        window._nav.widget("settingsInterface").clicked.emit(True)
        picker = window._settingsInterface._theme_picker
        items = [
            window._nav.widget(route + "Interface")
            for route in ("dashboard", "install", "officeInstall", "mcpServer", "settings")
        ]
        items.extend(picker.widget(mode) for mode in ("system", "light", "dark"))
        for mode in ("dark", "light", "system"):
            picker.setCurrentItem(mode)
            if mode == "system":
                app.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Dark)
            app.processEvents()
            dark = mode != "light"
            for item in items:
                icon = item.icon().pixmap(24, 24).toImage()
                pixels = [icon.pixelColor(x, y) for x in range(icon.width()) for y in range(icon.height())]
                opaque = [pixel for pixel in pixels if pixel.alpha() > 200]
                assert opaque and all((pixel.lightness() > 235) == dark for pixel in opaque)

            image = window.grab().toImage()
            sidebar = image.pixelColor(12, image.height() // 2)
            body = image.pixelColor(image.width() - 4, image.height() // 2)
            if dark:
                assert sidebar.lightness() < body.lightness() < 60
            else:
                assert body.lightness() > 200
    finally:
        window.close()
        window.deleteLater()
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
