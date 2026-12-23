"""Exercise the release workflow without replacing a developer's installation."""

import hashlib
import os
import plistlib
import shutil
import subprocess
import sys
import time
import zipfile
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

from gui.update import dialog, install, release


@pytest.mark.parametrize("system,arch,path,kind,asset", [
    ("win32", "AMD64", "wence_ai.exe", "win-portable", "windows-x86_64-full.zip"),
    ("linux", "x86_64", "wence_ai", "portable", "linux-x86_64-full.zip"),
    ("linux", "x86_64", "/opt/wence-ai/wence_ai", "deb", "linux-x86_64.deb"),
    ("darwin", "arm64", "WenCe AI.app/Contents/Resources/wence_ai/wence_ai", "mac", "macos-arm64-app.zip"),
])
def test_release_target(system, arch, path, kind, asset, tmp_path):
    target = install.select_target(system, arch, Path(path) if path.startswith("/") else tmp_path / path)
    assert (target.kind, target.asset) == (kind, "wence_ai-" + asset)


def test_windows_installer_and_unsupported_architecture(tmp_path):
    (tmp_path / "unins000.dat").touch()
    target = install.select_target("win32", "AMD64", tmp_path / "wence_ai.exe")
    assert target.kind == "inno" and target.asset.endswith("-installer.exe")
    with pytest.raises(ValueError):
        install.select_target("darwin", "x86_64", tmp_path / "wence_ai")


class Response(BytesIO):
    status = 200


@pytest.mark.parametrize("fault", ["none", "digest", "truncated", "resumed", "overlong", "wrong range", "missing asset"])
def test_download_uses_official_digest_and_validates_stream(monkeypatch, tmp_path, fault):
    data = b"verified bytes"
    asset = {"name": "test.zip", "size": len(data), "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
             "browser_download_url": "https://mirror.invalid/other"}
    meta = Mock(return_value=("v1.0", {"assets": [] if fault == "missing asset" else [asset]}))
    monkeypatch.setattr(release, "_release", meta)
    calls = []

    def fetch(request, timeout, *, context):
        assert context is release._tls_context()
        official = release.REPOSITORY + "/releases/download/v1.0/test.zip"
        assert request.full_url in (official, "https://gh-proxy.com/" + official)
        calls.append(request.get_header("Range"))
        if fault in {"resumed", "wrong range", "truncated"}:
            if len(calls) == 1:
                return Response(data[:2])
            resp = Response(b"" if fault == "truncated" else data[2:])
            resp.status = 206
            start = 1 if fault == "wrong range" else 2
            resp.headers = {"Content-Range": f"bytes {start}-{len(data) - 1}/{len(data)}"}
            return resp
        if fault == "digest":
            return Response(b"x" * len(data))
        return Response(data + b"x" if fault == "overlong" else data)

    monkeypatch.setattr(release, "urlopen", fetch)
    progress = []
    args = ("v1.0", "test.zip", tmp_path, lambda: None, progress.append)
    if fault in {"none", "resumed"}:
        assert release.download_asset(*args).read_bytes() == data
        assert progress[0] == 0 and progress[-1] == 100
    else:
        with pytest.raises((ValueError, EOFError)):
            release.download_asset(*args)
    if fault == "resumed":
        assert calls == [None, "bytes=2-"]
    meta.assert_called_once_with(release.RELEASES_API, args[-2])


def test_same_number_stable_release_updates_prerelease():
    assert release.version_key("v0.7.0") > release.version_key("v0.7.0-beta.1")
    assert release.version_key("v1.0.0") == release.version_key("v1.0")


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Uses Linux unzip and POSIX executable bits")
@pytest.mark.parametrize("page", ["home", "settings"])
def test_linux_portable_upgrade_and_restart(tmp_path, page):
    target_dir = tmp_path / "portable install"
    target_dir.mkdir()
    (target_dir / "_internal").mkdir()
    exe = target_dir / "wence_ai"
    exe.write_text("previous")
    (target_dir / "user config").write_text("keep")
    marker = tmp_path / "restarted"
    dist = tmp_path / "wence_ai"
    (dist / "_internal").mkdir(parents=True)
    (dist / "_internal/version").write_text("new")
    (dist / "wence_ai").write_text('#!/bin/sh\nprintf ready > "$UPDATE_TEST_MARKER"\n')
    (dist / "wence_ai").chmod(0o755)
    archive = tmp_path / "release.zip"
    with zipfile.ZipFile(archive, "w") as out:
        for item in dist.rglob("*"):
            out.write(item, item.relative_to(tmp_path))
    # Let the temporary old process exit normally and exercise the actual relaunch helper.
    script = """
import hashlib, sys
from io import BytesIO
from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from gui.update import dialog, install, release
from gui.desktop.preferences import DesktopPreferences
from gui.views import home_interface, settings_interface
from gui.update.controller import UpdateController
from PySide6.QtCore import QSettings
exe, archive = map(Path, sys.argv[1:3])
target = install.select_target("linux", "x86_64", exe)
data = archive.read_bytes()
class Response(BytesIO):
    status = 200
release.urlopen = lambda *a, **kw: Response(data)
release._release = lambda url, check_cancel: ("v1.2-beta.2", {"prerelease": True, "assets": [{"name": target.asset, "size": len(data),
                                  "digest": "sha256:" + hashlib.sha256(data).hexdigest()}]})
dialog.current_target = lambda: target
release.read_local_version = lambda: "v1.0"
app = QApplication([])
updates = UpdateController()
if sys.argv[3] == "settings":
    prefs = DesktopPreferences(store=QSettings(str(exe.parent / "settings.ini"), QSettings.IniFormat))
    view = settings_interface.SettingsInterface(prefs, updates)
    button = view._update_button
else:
    view = home_interface.HomeInterface(updates)
    button = view._download_button
updates.checkFinished.connect(lambda result: QTimer.singleShot(0, button.click))
view.show()
QTimer.singleShot(10000, lambda: app.exit(2))
sys.exit(app.exec())
"""
    subprocess.run([sys.executable, "-c", script, str(exe), str(archive), page], cwd=Path(__file__).resolve().parents[1],
                   check=True, env={**os.environ, "UPDATE_TEST_MARKER": str(marker)})
    for _ in range(100):
        if marker.exists():
            break
        time.sleep(.05)
    assert marker.read_text() == "ready"
    assert (target_dir / "user config").read_text() == "keep"
    assert (target_dir / "_internal/version").read_text() == "new"


def test_portable_swap_restores_old_install_on_partial_failure(tmp_path):
    exe = tmp_path / "wence_ai"
    exe.write_text("previous")
    (tmp_path / "_internal").mkdir()
    (tmp_path / "_internal/old").touch()
    stage = tmp_path / "stage"
    (stage / "_internal").mkdir(parents=True)
    backup = tmp_path / "backup"
    backup.mkdir()
    with pytest.raises(FileNotFoundError):
        install._replace_portable(exe, stage, backup)
    assert exe.read_text() == "previous"
    assert (tmp_path / "_internal/old").exists()


@pytest.mark.skipif(sys.platform != "linux", reason="Linux package manager")
@pytest.mark.parametrize("denied", [True, False])
def test_deb_permission_and_restart(monkeypatch, tmp_path, denied):
    monkeypatch.setattr(os, "geteuid", lambda: 1000)
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/pkexec")
    native = Mock(side_effect=OSError("Permission denied") if denied else None)
    restart = Mock()
    monkeypatch.setattr(install, "_run_installer", native)
    monkeypatch.setattr(install, "_restart_unix", restart)
    exe = Path("/opt/wence-ai/wence_ai")
    archive = tmp_path / "release.deb"
    args = (install.select_target("linux", "x86_64", exe), archive, tmp_path, Mock(), Mock())
    if denied:
        with pytest.raises(OSError):
            install.install(*args)
        restart.assert_not_called()
    else:
        install.install(*args)
        restart.assert_called_once_with([str(exe)])
    args = native.call_args.args[0]
    assert args[0] == "/usr/bin/pkexec" and args[-1] == str(archive)
    assert args[1:-1] in (["/usr/bin/apt-get", "-y", "--no-remove", "install"], ["/usr/bin/dpkg", "--install"])


def test_modal_cancel_cleans_stage_and_keeps_app_open(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    owner = QWidget()
    owner.show()
    modal = dialog.UpdateDialog("v1.2", owner)
    monkeypatch.setattr(dialog, "current_target", lambda: install.Target("win-portable", "test.zip", tmp_path / "app"))
    installer = Mock()
    entered = []

    def download(tag, name, work, check, progress):
        (work / "partial").touch()
        progress(50)
        while True:
            check()
            time.sleep(.01)

    def check_ui(value):
        if value == 50:
            entered.append((app.activeModalWidget() is modal, modal.windowModality()))
            modal.reject()
            modal.close()
            entered.append(modal.isVisible())
            modal.cancel_button.click()

    modal.job.progress.connect(check_ui, Qt.QueuedConnection)
    monkeypatch.setattr(dialog, "download_asset", download)
    monkeypatch.setattr(dialog, "install", installer)
    assert modal.run_update() == modal.DialogCode.Rejected
    assert entered == [(True, Qt.ApplicationModal), True]
    assert not modal.job.error and owner.isVisible()
    assert list(tmp_path.iterdir()) == []
    installer.assert_not_called()
    owner.close()


@pytest.mark.skipif(sys.platform != "darwin", reason="Uses native macOS ditto")
def test_native_mac_install(tmp_path, monkeypatch):
    source = tmp_path / "build/WenCe AI.app"
    bundle = tmp_path / "installed/WenCe AI.app"
    for app in (source, bundle):
        (app / "Contents/Resources/wence_ai").mkdir(parents=True)
        (app / "Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "ai.wence.WordAgent"}))
        (app / "Contents/Resources/wence_ai/wence_ai").write_text(app.parent.name)
    archive = tmp_path / "release.zip"
    subprocess.run(["/usr/bin/ditto", "-c", "-k", "--keepParent", str(source), str(archive)], check=True)
    restart = Mock()
    monkeypatch.setattr(install, "_restart_unix", restart)
    exe = bundle / "Contents/Resources/wence_ai/wence_ai"
    install.install(install.select_target("darwin", "arm64", exe), archive, tmp_path, Mock(), Mock())
    assert exe.read_text() == "build"
    restart.assert_called_once_with(["/usr/bin/open", "-n", str(bundle)])


@pytest.mark.skipif(sys.platform != "win32", reason="Uses native Windows PowerShell")
def test_native_windows_portable_handoff(tmp_path):
    target = tmp_path / "installed app"
    work = target / "stage"
    (target / "_internal").mkdir(parents=True)
    work.mkdir()
    exe = target / "wence_ai.exe"
    exe.write_bytes(b"previous")
    (target / "user-data").touch()
    archive = work / "release.zip"
    with zipfile.ZipFile(archive, "w") as out:
        out.write(Path(os.environ["SystemRoot"]) / "System32/where.exe", "wence_ai/wence_ai.exe")
        out.writestr("wence_ai/_internal/version", "new")
    script = """
from pathlib import Path
import sys
from gui.update.install import install, select_target
exe, archive = map(Path, sys.argv[1:])
install(select_target("win32", "AMD64", exe), archive, archive.parent, lambda: None, lambda: None)
"""
    subprocess.run([sys.executable, "-c", script, str(exe), str(archive)],
                   cwd=Path(__file__).resolve().parents[1], check=True)
    for _ in range(200):
        if not work.exists():
            break
        time.sleep(.05)
    assert not work.exists()
    assert (target / "_internal/version").read_text() == "new"
    assert (target / "user-data").exists()


def test_local_version_comes_from_new_bundle_after_restart(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("APP_VERSION=v1.1.0\n")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    monkeypatch.setenv("APP_VERSION", "v1.0.0")
    assert release.read_local_version() == "v1.1.0"


@pytest.mark.parametrize("kind", ["inno", "win-portable"])
def test_windows_hands_verified_package_to_helper_after_preparation(tmp_path, monkeypatch, kind):
    work = tmp_path / "stage"
    work.mkdir()
    package = work / ("installer.exe" if kind == "inno" else "portable.zip")
    target = install.Target(kind, package.name, tmp_path / "wence_ai.exe")
    if kind == "win-portable":
        with zipfile.ZipFile(package, "w") as out:
            out.writestr("wence_ai/wence_ai.exe", "new")
            out.writestr("wence_ai/_internal/version", "v1")
    else:
        package.touch()
    handoff = Mock()
    monkeypatch.setattr(install, "_windows_handoff", handoff)
    authorize = Mock()
    assert install.install(target, package, work, Mock(), authorize)
    authorize.assert_called_once()
    handoff.assert_called_once_with(target, work, package)
    if kind == "win-portable":
        assert (work / "wence_ai/_internal/version").read_text() == "v1"


def test_existing_unrelated_mac_bundle_is_preserved(tmp_path):
    target = tmp_path / "WenCe AI.app"
    (target / "Contents").mkdir(parents=True)
    info = target / "Contents/Info.plist"
    info.write_bytes(plistlib.dumps({"CFBundleIdentifier": "example.other"}))
    with pytest.raises(ValueError, match="Unexpected application"):
        install._install_mac(target, tmp_path / "staged")
    assert info.is_file()
