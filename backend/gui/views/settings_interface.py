"""Desktop settings page."""

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (
    BodyLabel,
    ComboBox,
    HorizontalSeparator,
    InfoBar,
    SegmentedWidget,
    SimpleCardWidget,
    StrongBodyLabel,
    SwitchButton,
    TitleLabel,
)

from gui import autostart
from gui.preferences import DesktopSvg
from gui.i18n import SUPPORTED, get_locale, set_locale, subscribe_locale_changed, t

LANGUAGE_NAMES = {
    "en-US": "English",
    "zh-CN": "简体中文",
    "id-ID": "Bahasa Indonesia",
    "ja-JP": "日本語",
    "ko-KR": "한국어",
    "vi-VN": "Tiếng Việt",
}
MODE_ICONS = {"system": "follow_system.svg", "light": "light.svg", "dark": "dark.svg"}


class SettingsInterface(QWidget):
    def __init__(self, preferences, parent=None):
        super().__init__(parent)
        self.setObjectName("settingsInterface")
        self._labels = {}
        self._controls = {}
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(28, 24, 28, 28)
        self._layout.setSpacing(12)

        self._title = TitleLabel(self)
        self._layout.addWidget(self._title)
        self._layout.addSpacing(4)

        self._lang_picker = ComboBox(self)
        self._lang_picker.setMinimumWidth(176)
        self._lang_picker.addItems([LANGUAGE_NAMES[code] for code in SUPPORTED])
        self._theme_picker = SegmentedWidget(self)
        for mode, filename in MODE_ICONS.items():
            self._theme_picker.addItem(mode, t(f"settings.{mode}"), icon=DesktopSvg(f"guiIcons:{filename}"))
        self._theme_picker.setCurrentItem(preferences.mode)
        self._add_group(
            "settings.appearance",
            (
                ("language.label", self._lang_picker),
                ("settings.theme", self._theme_picker),
            ),
        )
        self._layout.addSpacing(8)

        self._startup = SwitchButton(self)
        self._tray = SwitchButton(self)
        for switch in (self._startup, self._tray):
            switch.setOnText("")
            switch.setOffText("")
            switch.setSpacing(0)
        self._add_group(
            "settings.window",
            (
                ("settings.startup", self._startup),
                ("settings.closeToTray", self._tray),
            ),
        )
        self._tray.setChecked(preferences.close_to_tray)
        try:
            self._startup.setChecked(autostart.is_enabled())
        except OSError as exc:
            self._startup.setDisabled(True)
            self._startup.setToolTip(str(exc))

        self._layout.addStretch()
        self._retranslate(get_locale())
        self._lang_picker.currentIndexChanged.connect(lambda index: set_locale(SUPPORTED[index]))
        self._theme_picker.currentItemChanged.connect(preferences.set_mode)
        self._startup.checkedChanged.connect(self._set_startup)
        self._tray.checkedChanged.connect(preferences.set_close_to_tray)
        subscribe_locale_changed(self._retranslate)

    def _add_group(self, heading, rows):
        title = StrongBodyLabel(self)
        self._labels[heading] = title
        self._layout.addWidget(title)
        card = SimpleCardWidget(self)
        card.setBorderRadius(10)
        group = QVBoxLayout(card)
        group.setContentsMargins(1, 1, 1, 1)
        group.setSpacing(0)
        for index, (key, control) in enumerate(rows):
            if index:
                group.addWidget(HorizontalSeparator(card))
            row = QHBoxLayout()
            row.setContentsMargins(18, 0, 16, 0)
            label = BodyLabel(card)
            label.setMinimumHeight(56)
            label.setBuddy(control)
            self._labels[key] = label
            self._controls[key] = control
            row.addWidget(label, 1)
            row.addWidget(control, 0, Qt.AlignVCenter)
            group.addLayout(row)
        self._layout.addWidget(card)

    def _retranslate(self, locale):
        self._title.setText(t("nav.settings"))
        for key, label in self._labels.items():
            label.setText(t(key))
        for key, control in self._controls.items():
            control.setAccessibleName(t(key))
        for mode in MODE_ICONS:
            self._theme_picker.setItemText(mode, t(f"settings.{mode}"))
        with QSignalBlocker(self._lang_picker):
            self._lang_picker.setCurrentIndex(SUPPORTED.index(locale))

    def _set_startup(self, enabled):
        try:
            autostart.set_enabled(enabled)
        except OSError as exc:
            with QSignalBlocker(self._startup):
                self._startup.setChecked(not enabled)
            InfoBar.error(t("settings.startupError"), str(exc), parent=self)
