"""Persist the desktop appearance and window preferences for the current user."""

from PySide6.QtCore import QObject, QSettings

from .theme import DesktopTheme


class DesktopPreferences(QObject):
    def __init__(self, parent: QObject | None = None, store: QSettings | None = None):
        super().__init__(parent)
        self.store = store if store is not None else QSettings("WenCeAI", "WenCeAI")
        mode = self.store.value("desktop/appearance", "system")
        self._theme = DesktopTheme(mode if mode in ("system", "light", "dark") else "system", self)

    @property
    def mode(self) -> str:
        return self._theme.mode

    def set_mode(self, mode: str) -> None:
        if mode == self.mode:
            return
        self._save("desktop/appearance", mode)
        self._theme.set_mode(mode)

    @property
    def close_to_tray(self) -> bool:
        return self.store.value("desktop/closeToTray", True, type=bool)

    def set_close_to_tray(self, enabled: bool) -> None:
        self._save("desktop/closeToTray", enabled)

    def _save(self, key: str, value: str | bool) -> None:
        self.store.setValue(key, value)
        self.store.sync()
