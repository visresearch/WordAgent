"""Manage the current user's login item for the desktop application."""

import configparser
import os
from pathlib import Path
import plistlib
import subprocess
import sys

from PySide6.QtCore import QIODevice, QSaveFile

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_APP_NAME = "WenCe AI"


def _command():
    if getattr(sys, "frozen", False):
        return [sys.executable]
    python = Path(sys.executable)
    if sys.platform == "win32" and python.with_name("pythonw.exe").exists():
        python = python.with_name("pythonw.exe")
    return [str(python), str(Path(__file__).resolve().parents[1] / "main.py")]


def _login_file():
    if sys.platform == "darwin":
        return Path.home() / "Library/LaunchAgents/ai.wence.WordAgent.plist"
    config_dir = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(config_dir) / "autostart/wence-ai.desktop"


def is_enabled():
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
                return bool(winreg.QueryValueEx(key, _APP_NAME)[0])
        except FileNotFoundError:
            return False
    path = _login_file()
    if sys.platform == "darwin":
        return path.is_file()
    entry = configparser.ConfigParser(interpolation=None)
    try:
        with path.open(encoding="utf-8") as file:
            entry.read_file(file)
    except FileNotFoundError:
        return False
    except (configparser.Error, UnicodeDecodeError):
        return False
    return (
        entry.has_option("Desktop Entry", "Exec")
        and entry.get("Desktop Entry", "Hidden", fallback="false").lower() != "true"
        and entry.get("Desktop Entry", "X-GNOME-Autostart-enabled", fallback="true").lower() != "false"
    )


def _desktop_arg(arg):
    # Exec has its own quoting rules, applied after desktop-entry string unescaping.
    quoted = "".join("\\" + c if c in '\\"$`' else c for c in arg)
    return '"' + quoted.replace("\\", "\\\\").replace("%", "%%") + '"'


def set_enabled(enabled):
    if sys.platform == "win32":
        import winreg

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
            if enabled:
                winreg.SetValueEx(key, _APP_NAME, 0, winreg.REG_SZ, subprocess.list2cmdline(_command()))
            else:
                try:
                    winreg.DeleteValue(key, _APP_NAME)
                except FileNotFoundError:
                    pass
        return

    path = _login_file()
    if not enabled:
        path.unlink(missing_ok=True)
        return

    args = _command()
    work_dir = str(Path(args[-1]).parent)
    if sys.platform == "darwin":
        data = plistlib.dumps(
            {
                "Label": "ai.wence.WordAgent",
                "ProgramArguments": args,
                "WorkingDirectory": work_dir,
                "RunAtLoad": True,
            }
        )
    else:
        command = " ".join(_desktop_arg(arg) for arg in args)
        directory = work_dir.replace("\\", "\\\\")
        data = (
            f"[Desktop Entry]\nType=Application\nName={_APP_NAME}\nExec={command}\nPath={directory}\nTerminal=false\n"
        ).encode()

    path.parent.mkdir(parents=True, exist_ok=True)
    file = QSaveFile(str(path))
    if not file.open(QIODevice.WriteOnly) or file.write(data) != len(data) or not file.commit():
        raise OSError(file.errorString())
