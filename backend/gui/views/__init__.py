"""
视图模块
"""

from pathlib import Path

from PySide6.QtCore import QDir

from .main_window import MainWindow
from .home_interface import HomeInterface
from .wps_install_interface import InstallInterface
from .console_interface import ConsoleInterface
from .dashboard_interface import DashboardInterface

QDir.setSearchPaths("guiIcons", [str(Path(__file__).resolve().parents[1] / "resources" / "icon")])
