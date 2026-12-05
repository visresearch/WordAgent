"""Exercise first-time installation through WPS's native deployment endpoint."""

import base64
import json
import os
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import httpx
import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from gui import i18n
from gui import main as gui_main
from gui.views import wps_install_interface as interface
from gui.views.wps_install_interface import WpsAddon, WpsRelay, merge_addons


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


@pytest.mark.parametrize("confirm", [True, False])
@pytest.mark.parametrize("startup", ["connected", "launcher", "protocol", "subserver"])
def test_install_click_sends_native_request_and_waits_for_wps(monkeypatch, confirm, startup):
    app = QApplication.instance() or QApplication([])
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

    http_client = httpx.Client
    monkeypatch.setattr(
        interface.httpx, "Client", lambda **kwargs: http_client(transport=httpx.MockTransport(handler), **kwargs)
    )
    monkeypatch.setattr(gui_main, "ensure_wps_cloud_service", start_service)
    if interface.sys.platform == "win32":
        monkeypatch.setattr(interface.os, "startfile", open_protocol)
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
