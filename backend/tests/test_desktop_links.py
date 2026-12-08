from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes import desktop


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(desktop.router, prefix="/api")
    with TestClient(app, client=("127.0.0.1", 40000), headers={"Origin": "http://127.0.0.1:3880"}) as client:
        yield client


def test_open_project_link_preserves_chinese_fragment(client, monkeypatch):
    launch = Mock(return_value=True)
    monkeypatch.setattr(desktop.webbrowser, "open_new_tab", launch)
    url = "https://visresearch.github.io/WordAgent/guide/about.html#qq-交流群"
    response = client.post("/api/desktop/open-project-link", json={"url": url})
    assert response.status_code == 200
    launch.assert_called_once_with(
        "https://visresearch.github.io/WordAgent/guide/about.html#qq-%E4%BA%A4%E6%B5%81%E7%BE%A4"
    )


@pytest.mark.parametrize(
    ("origin", "url", "status"),
    [
        ("https://other.test", "https://github.com/visresearch/WordAgent", 403),
        ("http://localhost:3889", "file:///tmp/example", 400),
        ("http://localhost:3889", "https://other.test", 400),
    ],
)
def test_only_local_project_links_can_launch(client, monkeypatch, origin, url, status):
    launch = Mock()
    monkeypatch.setattr(desktop.webbrowser, "open_new_tab", launch)
    response = client.post("/api/desktop/open-project-link", headers={"Origin": origin}, json={"url": url})
    assert response.status_code == status
    launch.assert_not_called()


def test_missing_system_browser_is_reported(client, monkeypatch):
    monkeypatch.setattr(desktop.webbrowser, "open_new_tab", lambda url: False)
    response = client.post("/api/desktop/open-project-link", json={"url": "https://github.com/visresearch/WordAgent"})
    assert response.status_code == 503


@pytest.mark.parametrize(("skin", "follow_system", "scheme"), [
    ("2018white_dark", False, "dark"),
    ("2018white", False, "light"),
    ("2018white_dark", True, None),
    ("", False, None),
])
def test_wps_theme_uses_the_active_profile(client, monkeypatch, tmp_path, skin, follow_system, scheme):
    from PySide6 import QtCore

    settings_type = QtCore.QSettings
    filename = str(tmp_path / "WPS.ini")
    settings = settings_type(filename, settings_type.Format.IniFormat)
    settings.beginGroup("6.0/plugins/kskincenter")
    settings.setValue("users/curId", "active")
    settings.setValue("users/active/wpsoffice/lastSkin", skin)
    settings.setValue("users/other/wpsoffice/lastSkin", "black")
    settings.setValue("followSystem", follow_system)
    settings.sync()
    monkeypatch.setattr(QtCore, "QSettings", lambda *args: settings_type(filename, settings_type.Format.IniFormat))

    expected = {"scheme": scheme}
    if follow_system:
        expected["followSystem"] = True
    assert client.get("/api/desktop/wps-theme").json() == expected
