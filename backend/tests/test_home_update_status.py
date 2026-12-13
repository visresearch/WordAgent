"""Language changes preserve the startup update check and its result."""

import os
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication
from qfluentwidgets import Theme, setTheme, theme

from gui import i18n
from gui.desktop.theme import SECONDARY_TEXT, WARNING_TEXT
from gui.update import dialog, release
from gui.update.controller import UpdateController
from gui.update.install import Target
from gui.views.settings_interface import SettingsInterface
from gui.views import home_interface


@pytest.fixture
def home(monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(i18n, "_initialized", True)
    monkeypatch.setattr(i18n, "_current", "en-US")
    monkeypatch.setattr(i18n, "_write_to_user_settings", lambda _: None)
    monkeypatch.setattr(i18n, "_write_to_qsettings", lambda _: None)
    monkeypatch.setattr(release, "read_local_version", lambda: "v1.0.0")
    start_check = Mock()
    notification = Mock()
    monkeypatch.setattr(release, "check_latest_release_async", start_check)
    monkeypatch.setattr(home_interface.InfoBar, "warning", notification)
    widget = home_interface.HomeInterface(UpdateController())
    app.processEvents()
    start_check.assert_called_once_with(widget.updates.checkFinished.emit)
    yield widget, app, start_check, notification
    widget.close()
    widget.deleteLater()
    app.processEvents()


@pytest.mark.parametrize(
    "result, status_key, update_key, download_visible, notification_count",
    [
        (None, "runningChecking", "checking", False, 0),
        ({"ok": False}, "runningNoUpdateInfo", "failed", False, 0),
        ({"ok": True, "latest_tag": "v1.0.0"}, "runningLatest", "latest", False, 0),
        ({"ok": True, "latest_tag": "v1.1.0"}, "newVersion", "new", True, 1),
    ],
)
def test_language_switch_preserves_update_status(
    home, result, status_key, update_key, download_visible, notification_count
):
    widget, app, start_check, notification = home
    if result is not None:
        widget.updates.checkFinished.emit(result)
    for locale in i18n.SUPPORTED[1:] + ("en-US",):
        i18n.set_locale(locale)
        app.processEvents()
        tag = (result or {}).get("latest_tag", "")
        assert i18n.get_locale() == locale
        assert widget._status_label.text() == i18n.t(f"home.status.{status_key}", tag=tag)
        assert widget._update_label.text() == i18n.t(f"home.update.{update_key}", tag=tag)
        assert (not widget._download_button.isHidden()) == download_visible
        assert notification.call_count == notification_count
        start_check.assert_called_once_with(widget.updates.checkFinished.emit)


def test_pending_check_finishes_in_selected_language(home):
    widget, app, start_check, notification = home
    i18n.set_locale("zh-CN")
    app.processEvents()
    assert widget._update_label.text() == i18n.t("home.update.checking")

    widget.updates.checkFinished.emit({"ok": True, "latest_tag": "v1.1.0"})
    assert widget._status_label.text() == i18n.t("home.status.newVersion", tag="v1.1.0")
    assert widget._update_label.text() == i18n.t("home.update.new", tag="v1.1.0")
    assert not widget._download_button.isHidden()
    notification.assert_called_once()
    assert notification.call_args.kwargs["title"] == i18n.t("home.infobar.newVersion.title")
    start_check.assert_called_once_with(widget.updates.checkFinished.emit)


def test_settings_can_retry_check_and_install_the_same_beta_shown_on_home(home, monkeypatch):
    home_page, app, start_check, _ = home
    updates = home_page.updates
    settings = SettingsInterface(Mock(mode="system", close_to_tray=True), updates)
    settings.resize(700, 500)
    settings.show()
    original_theme = theme()
    try:
        i18n.set_locale("zh-CN")
        button = settings._update_button
        current = settings._current_version
        status = settings._update_status
        assert current.text() == home_page._version_label.text() == "当前版本：v1.0.0"
        assert not button.isEnabled()
        updates.checkFinished.emit({"ok": False, "error": "HTTP 403"})
        assert status.toolTip() == home_page._update_label.toolTip() == "HTTP 403"
        assert button.isEnabled() and button.text() == "检查更新"
        button.click()
        button.click()
        assert start_check.call_count == 2 and not button.isEnabled()

        updates.checkFinished.emit({"ok": True, "latest_tag": "v1.0.0"})
        assert status.text() == "已是最新版本" and button.isEnabled()
        button.click()
        updates.checkFinished.emit({"ok": True, "latest_tag": "v1.1.0-beta.2"})
        app.processEvents()
        assert status.text() == home_page._update_label.text() == "有最新版本：v1.1.0-beta.2"
        for mode, grey, orange in zip((Theme.LIGHT, Theme.DARK), SECONDARY_TEXT, WARNING_TEXT):
            setTheme(mode)
            app.processEvents()
            assert current.palette().color(current.foregroundRole()).name() == grey
            assert status.palette().color(status.foregroundRole()).name() == orange
        assert current.mapTo(settings, current.rect().topRight()).x() < status.mapTo(settings, status.rect().topLeft()).x()
        assert status.mapTo(settings, status.rect().topRight()).x() < button.mapTo(settings, button.rect().topLeft()).x()
        assert button.text() == "更新到最新版本" and not home_page._download_button.isHidden()
        assert home_page._update_label.text().endswith("v1.1.0-beta.2")
        install = Mock()
        monkeypatch.setattr(updates, "install_available", install)
        button.click()
        install.assert_called_once_with(settings)
        assert start_check.call_count == 3
        assert not status.toolTip()
        i18n.set_locale("en-US")
        assert current.text() == "Current version: v1.0.0"
        assert status.text() == "New version: v1.1.0-beta.2"
    finally:
        setTheme(original_theme)
        settings.close()
        settings.deleteLater()


@pytest.mark.parametrize("failed_step", ["download", "install"])
def test_settings_offers_manual_recheck_after_update_failure(home, monkeypatch, tmp_path, failed_step):
    home_page, _, start_check, new_version_notice = home
    updates = home_page.updates
    settings = SettingsInterface(Mock(mode="system", close_to_tray=True), updates)
    monkeypatch.setattr(dialog, "current_target", lambda: Target("portable", "update.zip", tmp_path / "app"))
    error = "Download timed out" if failed_step == "download" else "Permission denied"
    download = Mock(return_value=tmp_path / "update.zip")
    install = Mock()
    (download if failed_step == "download" else install).side_effect = OSError(error)
    monkeypatch.setattr(dialog, "download_asset", download)
    monkeypatch.setattr(dialog, "install", install)
    monkeypatch.setattr(home_interface.InfoBar, "error", Mock())
    try:
        i18n.set_locale("zh-CN")
        available = {"ok": True, "latest_tag": "v1.1.0-beta.2"}
        updates.checkFinished.emit(available)
        button = settings._update_button
        button.click()
        assert settings._update_status.toolTip() == error
        assert settings._update_status.text() == "有最新版本：v1.1.0-beta.2"
        assert button.text() == "检查更新" and button.isEnabled()
        assert start_check.call_count == new_version_notice.call_count == 1

        button.click()
        assert start_check.call_count == 2 and not button.isEnabled()
        updates.checkFinished.emit(available)
        assert button.text() == "更新到最新版本" and button.isEnabled()
        assert not settings._update_status.toolTip()
        assert download.call_count == 1
        assert install.call_count == (1 if failed_step == "install" else 0)
    finally:
        settings.close()
        settings.deleteLater()
