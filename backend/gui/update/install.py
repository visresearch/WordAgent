"""Stage a verified package and hand it to the installed distribution's updater."""

import ctypes
import os
import platform
import plistlib
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from zipfile import ZipFile


@dataclass(frozen=True)
class Target:
    kind: str
    asset: str
    path: Path


def select_target(system, machine, executable: Path) -> Target:
    machine = machine.lower()
    if system == "darwin" and machine in {"arm64", "aarch64"}:
        bundle = next((p for p in executable.parents if p.suffix.lower() == ".app"), None)
        if bundle and executable.relative_to(bundle) == Path("Contents/Resources/wence_ai/wence_ai"):
            if str(bundle).startswith("/Volumes/") or "/AppTranslocation/" in str(bundle):
                bundle = Path("/Applications/WenCe AI.app")
            return Target("mac", "wence_ai-macos-arm64-app.zip", bundle)
    if machine in {"amd64", "x86_64"}:
        if system == "linux" and executable.name == "wence_ai":
            if executable == Path("/opt/wence-ai/wence_ai"):
                return Target("deb", "wence_ai-linux-x86_64.deb", executable)
            return Target("portable", "wence_ai-linux-x86_64-full.zip", executable)
        if system == "win32" and executable.name.lower() == "wence_ai.exe":
            installed = any(executable.parent.glob("unins*.dat"))
            asset = "installer.exe" if installed else "full.zip"
            return Target("inno" if installed else "win-portable", f"wence_ai-windows-x86_64-{asset}", executable)
    raise ValueError(f"No release package for {system} / {machine} at {executable}")


def current_target():
    if not getattr(sys, "frozen", False):
        from gui.i18n import t
        raise ValueError(t("updater.source"))
    return select_target(sys.platform, platform.machine(), Path(sys.executable).resolve())


def _system_env():
    env = os.environ.copy()
    for name in ("LD_LIBRARY_PATH", "LIBPATH"):
        original = env.get(name + "_ORIG")
        if original is None:
            env.pop(name, None)
        else:
            env[name] = original
    for name in ("GIO_MODULE_DIR", "GIO_EXTRA_MODULES", "APP_VERSION"):
        env.pop(name, None)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def _extract(command, check_cancel):
    with subprocess.Popen(command, env=_system_env(), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) as proc:
        while True:
            try:
                _, error = proc.communicate(timeout=0.2)
                break
            except subprocess.TimeoutExpired:
                try:
                    check_cancel()
                except Exception:
                    proc.kill()
                    proc.communicate()
                    raise
    if proc.returncode:
        raise OSError(error.decode(errors="replace")[-1000:] or "Could not extract the release")
    check_cancel()


def _replace_portable(executable, staged, backup):
    # Swap only the two PyInstaller-managed entries. User files may live next to them.
    saved, placed = [], []
    try:
        for name in ("_internal", executable.name):
            current = executable.parent / name
            current.rename(backup / name)
            saved.append(name)
            (staged / name).rename(current)
            placed.append(name)
    except OSError:
        for name in reversed(placed):
            (executable.parent / name).rename(staged / name)
        for name in reversed(saved):
            (backup / name).rename(executable.parent / name)
        raise


def _restart_unix(command):
    script = 'while kill -0 "$1" 2>/dev/null; do sleep 0.2; done; shift; exec "$@"'
    subprocess.Popen(
        ["/bin/sh", "-c", script, "wence-restart", str(os.getpid()), *command],
        cwd=Path(command[0]).parent, env=_system_env(), start_new_session=True, stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def _windows_handoff(target, work, package):
    # The helper and its working directory must outlive the old PyInstaller runtime.
    helper = work / "install.ps1"
    shutil.copyfile(Path(__file__).with_name("install.ps1"), helper)
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    # PyInstaller sets a DLL search directory inherited by native child processes.
    frozen = getattr(sys, "frozen", False)
    if frozen:
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    try:
        proc = subprocess.Popen(
            [str(powershell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "RemoteSigned",
             "-File", str(helper), "-OldProcess", str(os.getpid()), "-Executable", str(target.path),
             "-Package", str(package), "-Kind", target.kind],
            cwd=work.parent, env=_system_env(), creationflags=subprocess.CREATE_NO_WINDOW,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    finally:
        if frozen:
            ctypes.windll.kernel32.SetDllDirectoryW(str(sys._MEIPASS))
    deadline = time.monotonic() + 15
    while not (work / "ready").is_file():
        if proc.poll() is not None:
            raise OSError(f"The update helper could not start (exit {proc.returncode}).")
        if time.monotonic() >= deadline:
            proc.kill()
            proc.wait()
            raise OSError("The Windows update helper did not become ready.")
        time.sleep(0.05)


def _run_installer(command):
    result = subprocess.run(command, env=_system_env(), capture_output=True)
    if result.returncode:
        detail = (result.stderr or result.stdout).decode(errors="replace").strip()
        raise OSError(detail[-1000:] or f"Installer exited with status {result.returncode}")


def _install_mac(bundle, staged):
    # Stage on the destination volume so each rename is atomic. Request macOS
    # authorization only when the Applications directory requires it.
    for app in (staged, bundle):
        if app.exists():
            with (app / "Contents/Info.plist").open("rb") as file:
                if plistlib.load(file).get("CFBundleIdentifier") != "ai.wence.WordAgent":
                    raise ValueError(f"Unexpected application at {app}")
    script = Path(__file__).with_name("install-macos.sh").read_text(encoding="utf-8")
    command = ["/bin/sh", "-c", script, "wence-update", str(staged), str(bundle)]
    if not os.access(bundle.parent, os.W_OK) or (bundle.exists() and not os.access(bundle, os.W_OK)):
        command = ["/usr/bin/osascript", "-e",
                   "on run argv\ndo shell script (item 1 of argv) with administrator privileges\nend run",
                   shlex.join(command)]
    _run_installer(command)


def install(target, package, work, check_cancel, begin_install):
    """Return True when a detached Windows worker takes ownership of work."""
    if target.kind == "deb":
        apt = Path("/usr/bin/apt-get")
        if apt.is_file():
            command = [str(apt), "-y", "--no-remove", "install", str(package)]
        else:
            command = ["/usr/bin/dpkg", "--install", str(package)]
        if os.geteuid() != 0:
            pkexec = shutil.which("pkexec")
            if not pkexec:
                raise OSError("Installing this Debian package requires polkit (pkexec).")
            command.insert(0, pkexec)
        begin_install()
        _run_installer(command)
        _restart_unix([str(target.path)])
    elif target.kind == "mac":
        _extract(["/usr/bin/ditto", "-x", "-k", str(package), str(work)], check_cancel)
        staged = work / "WenCe AI.app"
        if not (staged / "Contents/Resources/wence_ai/wence_ai").is_file():
            raise ValueError("Missing application in macOS release")
        begin_install()
        _install_mac(target.path, staged)
        _restart_unix(["/usr/bin/open", "-n", str(target.path)])
    elif target.kind == "portable":
        with tempfile.TemporaryDirectory(prefix=".wence-update-", dir=target.path.parent) as tmp:
            stage = Path(tmp)
            _extract(["unzip", "-q", str(package), "-d", str(stage)], check_cancel)
            source = stage / "wence_ai"
            if not os.access(source / target.path.name, os.X_OK) or not (source / "_internal").is_dir():
                raise ValueError("Incomplete Linux portable release")
            backup = stage / "previous"
            backup.mkdir()
            begin_install()
            _replace_portable(target.path, source, backup)
            _restart_unix([str(target.path)])
    elif target.kind in {"win-portable", "inno"}:
        if target.kind == "win-portable":
            with ZipFile(package) as archive:
                # Extract member-by-member so cancellation also works while staging.
                for entry in archive.infolist():
                    check_cancel()
                    archive.extract(entry, work)
            if not (work / "wence_ai/wence_ai.exe").is_file() or not (work / "wence_ai/_internal").is_dir():
                raise ValueError("Incomplete Windows portable release")
        begin_install()
        _windows_handoff(target, work, package)
        return True
    else:
        raise ValueError(f"Unknown installation type: {target.kind}")
    return False
