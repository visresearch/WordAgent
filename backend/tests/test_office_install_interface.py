"""Qt wiring for Word certificate operations. System dialogs are never opened."""

import os
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from gui import i18n
from gui.views import office_install_interface as view


def _wait_for_check(page):
    deadline = time.monotonic() + 4
    while page._busy and time.monotonic() < deadline:
        QTest.qWait(20)
    assert not page._busy


@pytest.fixture
def office_page(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(view, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(view, "_get_persistent_cert_dir", lambda: tmp_path)
    monkeypatch.setattr(view.OfficeInstallInterface, "_on_start_service", lambda self: None)
    monkeypatch.setattr(view.webbrowser, "open", Mock(side_effect=AssertionError("Browser should not open")))
    monkeypatch.setattr(view.InfoBar, "success", Mock())
    monkeypatch.setattr(view.InfoBar, "info", Mock())
    monkeypatch.setattr(i18n, "_initialized", True)
    monkeypatch.setattr(i18n, "_current", "zh-CN")
    page = view.OfficeInstallInterface()
    app.processEvents()
    try:
        yield page
    finally:
        _wait_for_check(page)
        page._server = None
        page.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


@pytest.mark.parametrize("outcome", ["success", "rejected", "failed"])
def test_mac_button_waits_for_verified_trust_and_never_opens_browser(office_page, monkeypatch, outcome):
    page = office_page
    cert, key = view._get_cert_paths()
    page._cert_paths = (cert, key)
    requested = threading.Event()
    release = threading.Event()
    checks = []

    def check(public, private, *, port, install):
        checks.append((public, private, port, install))
        if not install:
            return False
        requested.set()
        assert release.wait(timeout=3)
        if outcome == "rejected":
            raise PermissionError("Authorization canceled")
        return outcome == "success"

    monkeypatch.setattr(view, "check_word_certificate", check)
    page._service_result(object(), True, None)
    _wait_for_check(page)
    assert checks == [(cert, key, 3000, False)]
    assert "尚未信任" in page._cert_label.text()
    assert "macOS" in page._usage_label.text()
    assert "本地计算机" not in page._usage_label.text()

    try:
        page._install_cert_btn.click()
        assert requested.wait(timeout=2)
        assert "正在安装" in page._cert_label.text()
        assert not page._install_cert_btn.isEnabled()
        assert not page._stop_btn.isEnabled()
        page._install_cert_btn.click()
    finally:
        release.set()
    _wait_for_check(page)
    assert checks == [(cert, key, 3000, False), (cert, key, 3000, True)]
    assert page._install_cert_btn.isEnabled()
    assert page._stop_btn.isEnabled()
    view.webbrowser.open.assert_not_called()
    if outcome == "success":
        assert "已信任 localhost" in page._cert_label.text()
    else:
        assert "验证未通过" in page._cert_label.text()
        assert str(cert) in page._cert_label.text()


def test_mac_can_install_before_start_and_retranslate_status(office_page, monkeypatch):
    check = Mock(return_value=True)
    monkeypatch.setattr(view, "check_word_certificate", check)
    office_page._install_cert_btn.click()
    _wait_for_check(office_page)
    cert, key = view._get_cert_paths()
    check.assert_called_once_with(cert, key, port=None, install=True)
    assert office_page._start_btn.isEnabled()
    for locale in i18n.SUPPORTED:
        monkeypatch.setattr(i18n, "_current", locale)
        office_page._retranslate()
        local = i18n.MESSAGES[locale]["office"]["mac"]
        assert office_page._cert_label.text() == local["trusted"]
        assert local["usage"] in office_page._usage_label.text()
        assert "{path}" in local["failed"]


def test_windows_button_still_opens_the_system_wizard(office_page, monkeypatch):
    monkeypatch.setattr(view, "sys", SimpleNamespace(platform="win32"))
    open_file = Mock()
    monkeypatch.setattr(view.os, "startfile", open_file, raising=False)
    office_page._install_cert_btn.click()
    cert, _ = view._get_cert_paths()
    open_file.assert_called_once_with(str(cert))
    assert office_page._cert_label.isHidden()
    view.InfoBar.info.assert_called_once()
