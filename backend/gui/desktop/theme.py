"""Shared text colors, SVG icons and Qt theme synchronization."""

from PySide6.QtCore import QObject, Qt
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


class DesktopTheme(QObject):
    """Keep Qt and Fluent widgets in sync with the selected appearance."""

    def __init__(self, mode: str, parent: QObject):
        super().__init__(parent)
        setThemeColor("#667eea")
        self.app = QApplication.instance()
        self.hints = self.app.styleHints()
        self.hints.colorSchemeChanged.connect(self._apply_theme)
        self.app.paletteChanged.connect(self._palette_changed)
        self.set_mode(mode)

    def set_mode(self, mode: str) -> None:
        self.mode = mode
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
