"""
主窗口 - QWidget 基类 + qfluentwidgets 导航组件
"""

import platform
import ctypes

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCloseEvent, QIcon
from PySide6.QtWidgets import (
    QMainWindow,
    QWidget,
    QHBoxLayout,
    QVBoxLayout,
    QStackedWidget,
    QApplication,
)
from qfluentwidgets import (
    NavigationInterface,
    NavigationItemPosition,
    FluentIcon,
    isDarkTheme,
    qconfig,
    setCustomStyleSheet,
)

from gui.desktop.preferences import DesktopPreferences
from gui.desktop.theme import DesktopSvg
from .settings_interface import SettingsInterface
from .home_interface import HomeInterface
from .wps_install_interface import InstallInterface
from .office_install_interface import OfficeInstallInterface
from .mcp_server_interface import McpServerInterface
from .console_interface import ConsoleInterface
from .dashboard_interface import DashboardInterface
from gui.update.dialog import UpdateDialog
from gui.update.controller import UpdateController
from gui.i18n import subscribe_locale_changed, t


class MainWindow(QMainWindow):
    """主窗口"""

    updateActiveChanged = Signal(bool)

    def __init__(self):
        super().__init__()
        self.preferences = DesktopPreferences(self)
        self._tray_available = False
        self._allow_close = False
        self._initWindow()
        self._initUI()

    def _update_windows_title_bar(self):
        if platform.system() != "Windows":
            return

        hwnd = int(self.winId())
        value = ctypes.c_int(int(isDarkTheme()))
        size = ctypes.sizeof(value)
        DWMWA_USE_IMMERSIVE_DARK_MODE_NEW = 20
        DWMWA_USE_IMMERSIVE_DARK_MODE_OLD = 19

        try:
            dwmapi = ctypes.windll.dwmapi
            dwmapi.DwmSetWindowAttribute(
                hwnd,
                DWMWA_USE_IMMERSIVE_DARK_MODE_NEW,
                ctypes.byref(value),
                size,
            )
            dwmapi.DwmSetWindowAttribute(
                hwnd,
                DWMWA_USE_IMMERSIVE_DARK_MODE_OLD,
                ctypes.byref(value),
                size,
            )
        except Exception:
            pass

    def _initWindow(self):
        self.resize(900, 600)
        self.setMinimumSize(700, 500)
        self.setWindowTitle("WenCe AI")
        self.setWindowIcon(QIcon("guiIcons:robot.png"))

        screen = QApplication.primaryScreen().availableGeometry()
        self.move(
            screen.width() // 2 - self.width() // 2,
            screen.height() // 2 - self.height() // 2,
        )

    def _initUI(self):
        central = QWidget()
        central.setObjectName("centralWidget")
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._apply_theme()
        qconfig.themeChangedFinished.connect(self._apply_theme)

        # --- 左侧导航（qfluentwidgets NavigationInterface） ---
        self._nav = NavigationInterface(self, showMenuButton=False, showReturnButton=False)
        setCustomStyleSheet(
            self._nav.panel,
            "",
            "NavigationPanel[menu=false], NavigationPanel[menu=true] { background-color: #161618; "
            "border: none; border-right: 1px solid #343438; border-radius: 0; }",
        )
        self._nav.setFixedWidth(48)  # 收起状态宽度
        self._nav.setExpandWidth(160)

        # --- 右侧内容区 ---
        self._stack = QStackedWidget()

        self.updates = UpdateController(self)
        self.updates.updateActiveChanged.connect(self.updateActiveChanged)
        self._homeInterface = HomeInterface(self.updates, self)
        self._dashboardInterface = DashboardInterface(self)
        self._installInterface = InstallInterface(self)
        self._officeInstallInterface = OfficeInstallInterface(self)
        self._mcpServerInterface = McpServerInterface(self)
        self._settingsInterface = SettingsInterface(self.preferences, self.updates, self)
        self._consoleInterface = ConsoleInterface(self)

        self._stack.addWidget(self._homeInterface)
        self._stack.addWidget(self._dashboardInterface)
        self._stack.addWidget(self._installInterface)
        self._stack.addWidget(self._officeInstallInterface)
        self._stack.addWidget(self._mcpServerInterface)
        self._stack.addWidget(self._settingsInterface)
        self._stack.addWidget(self._consoleInterface)

        # 注册导航项
        self._nav.addItem(
            routeKey="homeInterface",
            icon=FluentIcon.HOME,
            text=t("nav.home"),
            tooltip=t("nav.home"),
            onClick=lambda: self._switchPage(self._homeInterface),
            position=NavigationItemPosition.TOP,
        )
        self._nav.addItem(
            routeKey="dashboardInterface",
            icon=DesktopSvg("guiIcons:dashboard.svg"),
            text=t("nav.dashboard"),
            tooltip=t("nav.dashboard"),
            onClick=lambda: self._switchPage(self._dashboardInterface),
            position=NavigationItemPosition.BOTTOM,
        )
        self._nav.addItem(
            routeKey="installInterface",
            icon=DesktopSvg("guiIcons:WPS.svg"),
            text=t("nav.wps"),
            tooltip=t("nav.wps"),
            onClick=lambda: self._switchPage(self._installInterface),
            position=NavigationItemPosition.TOP,
        )
        self._nav.addItem(
            routeKey="officeInstallInterface",
            icon=DesktopSvg("guiIcons:Office.svg"),
            text=t("nav.office"),
            tooltip=t("nav.office"),
            onClick=lambda: self._switchPage(self._officeInstallInterface),
            position=NavigationItemPosition.TOP,
        )
        self._nav.addItem(
            routeKey="mcpServerInterface",
            icon=DesktopSvg("guiIcons:mcp-server.svg"),
            text=t("nav.mcp"),
            tooltip=t("nav.mcp"),
            onClick=lambda: self._switchPage(self._mcpServerInterface),
            position=NavigationItemPosition.TOP,
        )
        self._nav.addItem(
            routeKey="settingsInterface",
            icon=DesktopSvg("guiIcons:setting.svg"),
            text=t("nav.settings"),
            tooltip=t("nav.settings"),
            onClick=lambda: self._switchPage(self._settingsInterface),
            position=NavigationItemPosition.BOTTOM,
        )
        self._nav.addItem(
            routeKey="consoleInterface",
            icon=FluentIcon.COMMAND_PROMPT,
            text=t("nav.console"),
            tooltip=t("nav.console"),
            onClick=lambda: self._switchPage(self._consoleInterface),
            position=NavigationItemPosition.BOTTOM,
        )

        root.addWidget(self._nav)
        root.addWidget(self._stack, 1)

        # 默认主页
        self._switchPage(self._homeInterface)
        self._nav.setCurrentItem("homeInterface")
        # 语言切换时刷新导航文案
        subscribe_locale_changed(self._retranslate_nav)

    def _retranslate_nav(self, _locale: str = ""):
        """Update navigation item texts after an interface language change."""
        labels = {
            "homeInterface": t("nav.home"),
            "dashboardInterface": t("nav.dashboard"),
            "installInterface": t("nav.wps"),
            "officeInstallInterface": t("nav.office"),
            "mcpServerInterface": t("nav.mcp"),
            "settingsInterface": t("nav.settings"),
            "consoleInterface": t("nav.console"),
        }
        for key, text in labels.items():
            item = self._nav.widget(key)
            item.setText(text)
            item.setToolTip(text)

    def _switchPage(self, widget):
        self._stack.setCurrentWidget(widget)

    def set_tray_available(self, available: bool):
        """设置是否启用托盘关闭行为。"""
        self._tray_available = available

    def on_application_state_changed(self, state):
        if state == Qt.ApplicationActive and (self.isHidden() or self.isMinimized()):
            self.show_from_tray()

    def show_from_tray(self):
        """从托盘或再次启动时恢复窗口，保留最大化状态和正在进行的对话框。"""
        if self.isMinimized():
            self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.show()
        target = QApplication.activeModalWidget() or self
        target.raise_()
        target.activateWindow()

    def quit_from_tray(self):
        """通过托盘菜单退出应用。"""
        if isinstance(QApplication.activeModalWidget(), UpdateDialog):
            return
        self._allow_close = True
        self.close()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def resizeEvent(self, event):
        self._nav.setFixedHeight(self.height())
        super().resizeEvent(event)

    def _apply_theme(self):
        background = "#1e1e21" if isDarkTheme() else "#f5f5f5"
        self.setStyleSheet(f"QMainWindow, QWidget#centralWidget {{ background-color: {background}; }}")
        if self.isVisible():
            self._update_windows_title_bar()

    def showEvent(self, event):
        super().showEvent(event)
        self._update_windows_title_bar()

    def closeEvent(self, event: QCloseEvent):
        if isinstance(QApplication.activeModalWidget(), UpdateDialog):
            event.ignore()
            return
        if self._tray_available and self.preferences.close_to_tray and not self._allow_close:
            event.ignore()
            self.hide()
            return
        super().closeEvent(event)
