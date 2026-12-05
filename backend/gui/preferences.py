"""Desktop appearance and window preferences."""

from PySide6.QtCore import QObject, QSettings, Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication
from qfluentwidgets import FluentIconBase, Theme, drawIcon, isDarkThemeMode, setTheme, setThemeColor, theme


# Light and dark text colors for labels and table items.
SECONDARY_TEXT = ("#66666e", "#b8b8c2")
SUCCESS_TEXT = ("#16803c", "#74dfa0")
WARNING_TEXT = ("#99530a", "#f7bc71")
ERROR_TEXT = ("#ba3038", "#ff9699")


class DesktopSvg(FluentIconBase):
    """Use the local SVG in light mode and the same paths in white in dark mode."""

    def __init__(self, path):
        self._path = path
        self._light = super().icon()
        self._dark = super().icon(color=Qt.white)

    def path(self, theme=Theme.AUTO):
        return self._path

    def icon(self, theme=Theme.AUTO, color=None):
        if color is not None:
            return super().icon(theme, color)
        return self._dark if isDarkThemeMode(theme) else self._light

    def render(self, painter, rect, theme=Theme.AUTO, **attributes):
        drawIcon(self.icon(theme), painter, rect, **attributes)


class DesktopPreferences(QObject):
    def __init__(self, parent=None, store=None):
        super().__init__(parent)
        setThemeColor("#667eea")  # Match the switches and save button in the frontend settings.
        self.store = store if store is not None else QSettings("WenCeAI", "WenCeAI")
        self.app = QApplication.instance()
        self.hints = self.app.styleHints()
        self.mode = self.store.value("desktop/appearance", "system")
        if self.mode not in ("system", "light", "dark"):
            self.mode = "system"
        self.hints.colorSchemeChanged.connect(self._apply_theme)
        self.app.paletteChanged.connect(self._palette_changed)
        self._apply_mode()

    def set_mode(self, mode):
        if mode == self.mode:
            return
        self.mode = mode
        self.store.setValue("desktop/appearance", mode)
        self.store.sync()
        self._apply_mode()

    def _apply_mode(self):
        if self.mode == "system":
            self.hints.unsetColorScheme()
        else:
            self.hints.setColorScheme(Qt.ColorScheme.Dark if self.mode == "dark" else Qt.ColorScheme.Light)
        self._apply_theme(self.hints.colorScheme())

    def _palette_changed(self, _palette):
        if self.mode == "system" and self.hints.colorScheme() == Qt.ColorScheme.Unknown:
            self._apply_theme(Qt.ColorScheme.Unknown)

    def _apply_theme(self, scheme):
        dark = self.mode == "dark"
        if self.mode == "system":
            if scheme == Qt.ColorScheme.Unknown:
                dark = self.app.palette().color(QPalette.Window).lightness() < 128
            else:
                dark = scheme == Qt.ColorScheme.Dark
        resolved = Theme.DARK if dark else Theme.LIGHT
        if theme() != resolved:
            setTheme(resolved)

    @property
    def close_to_tray(self):
        return self.store.value("desktop/closeToTray", True, type=bool)

    def set_close_to_tray(self, enabled):
        self.store.setValue("desktop/closeToTray", enabled)
        self.store.sync()
