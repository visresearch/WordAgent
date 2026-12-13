"""Exercise the native WPS deployment endpoint and the macOS local installer."""

import base64
import json
import os
import subprocess
import threading
import time
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from xml.etree import ElementTree

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import httpx
import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from gui import i18n
from gui import main as gui_main
from gui.views import wps_install_interface as interface
from gui.wps.addons import WpsAddon, merge_addons, published_addon
from gui.wps.macos import MacWpsConfig, manage_local_addon
from gui.wps.relay import WpsRelay


@pytest.mark.parametrize("body", [b"", b"null", b"[]"])
def test_empty_wps_configuration_keeps_install_available(body):
    def handler(request):
        assert request.method == "POST" and request.url.path == "/publishlist"
        return httpx.Response(200, content=body)

    with httpx.Client(base_url="http://127.0.0.1:58890", transport=httpx.MockTransport(handler)) as client:
        addon = WpsAddon("wence_word_plugin", "wps", "http://127.0.0.1:3880/jsplugindir/")
        rows = merge_addons(addon, WpsRelay(client).list_addons())
        assert len(rows) == 1
        assert rows[0].action == "enable"


def test_merge_installed_addons_identifies_updates_and_removals():
    bundled = WpsAddon("wence_word_plugin", "wps", "http://127.0.0.1:3880/jsplugindir/")
    previous = WpsAddon(bundled.name, bundled.addon_type, "http://127.0.0.1:3881/jsplugindir/")
    other = WpsAddon("other", "et", "http://example.test/addin/", online=False, version="1.0")
    rows = merge_addons(bundled, [previous, other])
    assert rows[0].action == "choose" and rows[0].installed == previous
    assert rows[1].action == "disable" and rows[1].installed == other


def _wait_until(predicate, timeout=4):
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        QTest.qWait(20)
    assert predicate()


@pytest.fixture
def relay_http(monkeypatch):
    """Keep the desktop tests offline, including the first refresh when a page opens."""
    handler = Mock(side_effect=httpx.ConnectError("service not running"))
    client = partial(httpx.Client, transport=httpx.MockTransport(handler))
    monkeypatch.setattr(interface.httpx, "Client", client)
    return handler


@pytest.mark.parametrize("confirm", [True, False])
@pytest.mark.parametrize("startup", ["connected", "launcher", "protocol", "subserver", "mac_protocol"])
def test_install_click_sends_native_request_and_waits_for_wps(monkeypatch, tmp_path, relay_http, confirm, startup):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    if startup == "mac_protocol":
        monkeypatch.setattr(interface, "sys", SimpleNamespace(platform="darwin"))
        startup = "protocol"
    monkeypatch.setattr(i18n, "_initialized", True)
    monkeypatch.setattr(i18n, "_current", "en-US")
    monkeypatch.setattr(interface.settings, "HOST", "127.0.0.1")
    monkeypatch.setattr(interface.settings, "PORT", 3880)

    connected = startup in ("connected", "subserver")
    installed = False
    requests = []
    waiting = threading.Event()
    confirmation = threading.Event()
    starts = []
    protocol_calls = []

    def start_service():
        nonlocal connected
        starts.append(True)
        connected = startup == "launcher"
        return connected

    def open_protocol(url):
        nonlocal connected
        protocol_calls.append(url)
        connected = True

    def handler(request):
        nonlocal installed
        if not connected:
            raise httpx.ConnectError("service not running", request=request)
        path = request.url.path
        if path == "/version":
            return httpx.Response(200, text="1.0.3")
        if path == "/publishlist":
            config = {
                "name": "wence_word_plugin",
                "addonType": "wps",
                "url": "http://127.0.0.1:3880/jsplugindir/",
                "online": "true",
                "enable": "true" if installed else "false",
            }
            return httpx.Response(200, json=[config] if installed else [])
        if path == "/redirect/runParams":
            verify = json.loads(base64.b64decode(request.content))
            assert verify["url"].endswith("/jsplugindir/ribbon.xml")
            return httpx.Response(200, text='<customUI xmlns="http://schemas.microsoft.com/office/2006/01/customui"/>')
        if path == "/deployaddons/runParams":
            if startup == "subserver" and not protocol_calls:
                return httpx.Response(503, json={"data": "Subserver not available."})
            requests.append(json.loads(base64.b64decode(request.content)))
            assert request.method == "POST"
            assert request.headers["Origin"] == "http://127.0.0.1:3880"
            assert request.headers["Content-Type"] == "text/plain;charset=UTF-8"
            waiting.set()
            assert confirmation.wait(5)
            installed = confirm
            return httpx.Response(200, text="OK" if confirm else "Canceled")
        raise AssertionError(path)

    relay_http.side_effect = handler
    monkeypatch.setattr(gui_main, "ensure_wps_cloud_service", start_service)
    if interface.sys.platform == "win32":
        monkeypatch.setattr(interface.os, "startfile", open_protocol)
    elif interface.sys.platform == "darwin":
        monkeypatch.setattr(interface.subprocess, "run", lambda args, **kwargs: open_protocol(args[1]))
    else:
        monkeypatch.setattr(interface.subprocess, "Popen", lambda args, **kwargs: open_protocol(args[1]))

    widget = interface.InstallInterface()
    try:
        widget.resize(850, 560)
        widget.show()
        _wait_until(lambda: not widget._busy)
        assert widget._table.columnCount() == 3
        assert [widget._table.horizontalHeaderItem(i).text() for i in range(3)] == ["Add-in name", "Manage", "Status"]
        assert widget._table.item(0, 0).data(Qt.UserRole) == "wence_word_plugin"
        assert not widget._table.item(0, 0).toolTip()
        assert widget._table.cellWidget(0, 1) is not None
        assert not hasattr(widget, "_clear_button")
        assert widget._buttons[0].text() == "Install"
        assert widget._buttons[0].isEnabled()
        widget._buttons[0].click()
        _wait_until(waiting.is_set)
        assert widget._busy and not widget._buttons[0].isEnabled()
        assert requests == [
            {
                "cmd": "enable",
                "name": "wence_word_plugin",
                "url": "http://127.0.0.1:3880/jsplugindir/",
                "addonType": "wps",
                "online": "true",
            }
        ]
        assert bool(starts) == (startup in ("launcher", "protocol"))
        assert protocol_calls == (
            ["ksoWPSCloudSvr://start=RelayHttpServer"] if startup in ("protocol", "subserver") else []
        )
        confirmation.set()
        _wait_until(lambda: not widget._busy)
        assert widget._buttons[0].text() == ("Uninstall" if confirm else "Install")
        assert widget._buttons[0].isEnabled()
        assert widget._rows[0].status == "valid"
        # Refreshing after WPS responds must not offset the embedded button.
        QTest.qWait(40)
        table = widget._table
        index = table.model().index(0, 1)
        button = widget._buttons[0]
        assert table.cellWidget(0, 1).geometry() == table.visualRect(index)
        center = button.mapTo(table.viewport(), button.rect().center())
        cell_center = table.visualRect(index).center()
        assert abs(center.x() - cell_center.x()) <= 1
        assert abs(center.y() - cell_center.y()) <= 1
        table.entered.emit(table.model().index(0, 0))
        assert table.itemDelegate().hoverRow == -1
    finally:
        confirmation.set()
        _wait_until(lambda: not widget._busy)
        widget.close()
        widget.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()


@pytest.fixture
def mac_publish(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    data = tmp_path / "Library/Containers/com.kingsoft.wpsoffice.mac/Data"
    data.mkdir(parents=True)
    return data / ".kingsoft/wps/jsaddons/publish.xml"


@pytest.fixture
def mac_widget(monkeypatch, mac_publish, relay_http):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(interface, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(i18n, "_initialized", True)
    monkeypatch.setattr(i18n, "_current", "zh-CN")
    monkeypatch.setattr(interface.settings, "HOST", "0.0.0.0")
    monkeypatch.setattr(interface.settings, "PORT", 3912)
    monkeypatch.setattr(gui_main, "ensure_wps_cloud_service", lambda: False)

    def no_handler(args, **kwargs):
        assert args == ["open", interface.RELAY_PROTOCOL]
        raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(interface.subprocess, "run", no_handler)
    widget = interface.InstallInterface()
    try:
        widget.resize(850, 560)
        widget.show()
        _wait_until(lambda: not widget._busy)
        yield widget
    finally:
        dialog = widget.findChild(QMessageBox)
        if dialog:
            dialog.reject()
        _wait_until(lambda: not widget._busy)
        widget.close()
        widget.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()


def test_mac_install_requires_confirmation_and_survives_refresh(mac_widget, mac_publish):
    widget = mac_widget
    url = "http://127.0.0.1:3912/jsplugindir/"
    assert widget._message_key == "macLocal"
    assert widget._rows[0].action == "enable"
    assert not mac_publish.parent.exists()

    def confirm_action(accept):
        widget._buttons[0].click()
        _wait_until(lambda: isinstance(QApplication.activeModalWidget(), QMessageBox))
        dialog = QApplication.activeModalWidget()
        assert widget._busy and not widget._buttons[0].isEnabled()
        assert "wence_word_plugin" in dialog.text()
        assert dialog.defaultButton().text() == "取消"
        if widget._rows[0].action == "enable":
            assert url in dialog.informativeText()
            assert not mac_publish.exists()
        if accept:
            next(button for button in dialog.buttons() if dialog.buttonRole(button) == QMessageBox.AcceptRole).click()
        else:
            dialog.defaultButton().click()
        _wait_until(lambda: not widget._busy)

    confirm_action(False)
    assert not mac_publish.parent.exists()
    confirm_action(True)
    assert widget._rows[0].action == "disable"
    assert widget._message_key == "macRestart" and "⌘Q" in widget._message.text()
    entry = ElementTree.parse(mac_publish).find("jspluginonline")
    assert entry.get("url") == url and entry.get("type") == "wps"
    assert entry.get("name") == "wence_word_plugin"
    widget._refresh_button.click()
    _wait_until(lambda: not widget._busy)
    assert widget._rows[0].installed.url == url
    confirm_action(False)
    assert widget._rows[0].action == "disable"
    confirm_action(True)
    assert widget._rows[0].action == "enable"
    assert ElementTree.parse(mac_publish).find("jspluginonline") is None


def test_mac_update_preserves_other_addins_and_deduplicates(mac_publish):
    mac_publish.parent.mkdir(parents=True)
    mac_publish.write_text(
        '<jsplugins custom="keep"><!--keep--><jsplugin name="offline" type="wps"/>'
        '<jspluginonline name="other" type="wps" url="other-url"/>'
        '<jspluginonline name="wence_word_plugin" type="et" url="sheet-url"/>'
        '<jspluginonline name="wence_word_plugin" type="wps" enable="false" url="disabled"/>'
        '<jspluginonline name="wence_word_plugin" type="wps" url="old-url"/></jsplugins>'
    )
    config = MacWpsConfig("wence_word_plugin", "wps")
    assert config.installed_url() == "old-url"
    url = "http://[::1]:3880/jsplugindir/"
    config.set_url(url)
    config.set_url(url)
    assert config.installed_url() == url
    assert len(ElementTree.parse(mac_publish).findall("jspluginonline")) == 3
    config.set_url(None)
    root = ElementTree.parse(mac_publish).getroot()
    assert root.get("custom") == "keep" and "<!--keep-->" in mac_publish.read_text()
    assert root.find("jsplugin").get("name") == "offline"
    assert [item.get("url") for item in root.findall("jspluginonline")] == ["other-url", "sheet-url"]


def test_mac_status_check_and_unknown_command_do_not_change_old_installation(mac_publish):
    original = published_addon("localhost", 3880)
    current = published_addon("localhost", 3912)
    manage_local_addon(original, "enable")
    saved = mac_publish.read_bytes()
    assert manage_local_addon(current).action == "choose"
    with pytest.raises(ValueError):
        manage_local_addon(current, "choose")
    assert mac_publish.read_bytes() == saved


@pytest.mark.parametrize("content", [b"<jsplugins>", b"<other/>", b""])
def test_mac_does_not_overwrite_unrecognized_config(mac_publish, content):
    mac_publish.parent.mkdir(parents=True)
    mac_publish.write_bytes(content)
    config = MacWpsConfig("wence_word_plugin", "wps")
    with pytest.raises(ElementTree.ParseError):
        config.set_url("http://127.0.0.1:3880/jsplugindir/")
    assert mac_publish.read_bytes() == content


def test_mac_refresh_guides_user_when_wps_has_not_run_or_xml_is_invalid(mac_widget, mac_publish):
    data = mac_publish.parents[3]
    data.rmdir()
    mac_widget._refresh_button.click()
    _wait_until(lambda: not mac_widget._busy)
    assert mac_widget._message_key == "macStartWps"
    assert not data.exists()

    mac_publish.parent.mkdir(parents=True)
    mac_publish.write_bytes(b"<jsplugins>")
    mac_widget._refresh_button.click()
    _wait_until(lambda: not mac_widget._busy)
    assert mac_widget._message_key == "macConfigError"
    assert mac_publish.read_bytes() == b"<jsplugins>"


@pytest.mark.parametrize("outcome", ["cancel", "timeout", "unsupported", "undelivered", "rejected"])
def test_mac_only_offers_fallback_when_deployment_unavailable(relay_http, mac_widget, mac_publish, outcome):
    calls = []

    def handler(request):
        if request.url.path == "/version":
            return httpx.Response(200, text="1.0.3")
        if request.url.path == "/publishlist":
            return httpx.Response(200, json=[])
        if request.url.path == "/redirect/runParams":
            return httpx.Response(200, text="<customUI/>")
        calls.append(request.url.path)
        if outcome == "timeout":
            raise httpx.ReadTimeout("waiting for user")
        if outcome == "unsupported":
            return httpx.Response(404)
        if outcome == "undelivered":
            return httpx.Response(406, json={"data": "Failed to send message to WPS."})
        if outcome == "rejected":
            return httpx.Response(406, json={"data": "Rejected"})
        return httpx.Response(200, text="Canceled")

    relay_http.side_effect = handler
    mac_widget._buttons[0].click()
    _wait_until(lambda: not mac_widget._busy or QApplication.activeModalWidget() is not None)
    assert calls == ["/deployaddons/runParams"]
    assert isinstance(QApplication.activeModalWidget(), QMessageBox) == (outcome in ("unsupported", "undelivered"))
    assert not mac_publish.exists()
