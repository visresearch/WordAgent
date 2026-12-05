"""Desktop appearance and window preferences."""

from PySide6.QtCore import QObject, QSettings, Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication
from qfluentwidgets import Theme, setTheme, theme


class DesktopPreferences(QObject):
    def __init__(self, parent=None, store=None):
        super().__init__(parent)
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
