"""Manage WenCe's entry in WPS for Mac when its deployment service is unavailable."""

from dataclasses import replace
from pathlib import Path
from xml.etree import ElementTree

from PySide6.QtCore import QIODevice, QSaveFile

from .addons import AddonRow, WpsAddon

CONFIG_ERRORS = (OSError, ElementTree.ParseError, ValueError, LookupError)


class MacWpsConfig:
    """Read and update a single online add-in in the user's WPS publish.xml."""

    def __init__(self, name: str, addon_type: str):
        # WPS creates its own sandbox on first launch. Never create it on its behalf.
        data = Path.home() / "Library/Containers/com.kingsoft.wpsoffice.mac/Data"
        data.stat()
        self.path = data / ".kingsoft/wps/jsaddons/publish.xml"
        self.name = name
        self.addon_type = addon_type

    def _read(self) -> ElementTree.Element:
        parser = ElementTree.XMLParser(target=ElementTree.TreeBuilder(insert_comments=True, insert_pis=True))
        try:
            root = ElementTree.parse(self.path, parser=parser).getroot()
        except FileNotFoundError:
            return ElementTree.Element("jsplugins")
        if root.tag != "jsplugins":
            raise ElementTree.ParseError(f"Unexpected WPS configuration root: {root.tag}")
        return root

    def _entries(self, root: ElementTree.Element) -> list[ElementTree.Element]:
        return [
            entry
            for entry in root.findall("jspluginonline")
            if entry.get("name") == self.name and entry.get("type") == self.addon_type
        ]

    def installed_url(self) -> str | None:
        for entry in self._entries(self._read()):
            url = entry.get("url")
            if url and entry.get("enable", "").lower() != "false":
                return url
        return None

    def set_url(self, url: str | None) -> None:
        # Read again after confirmation so another add-in installed in the meantime survives.
        root = self._read()
        entries = self._entries(root)
        if url is None and not entries:
            return
        for entry in entries:
            root.remove(entry)
        if url is not None:
            ElementTree.SubElement(
                root,
                "jspluginonline",
                name=self.name,
                type=self.addon_type,
                url=url,
                install=url.removesuffix("/jsplugindir/"),
                enable="true",
            )

        content = ElementTree.tostring(root, encoding="utf-8", xml_declaration=True)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        file = QSaveFile(str(self.path))
        if not file.open(QIODevice.WriteOnly) or file.write(content) != len(content) or not file.commit():
            raise OSError(file.errorString())


def manage_local_addon(bundled: WpsAddon, command: str = "") -> AddonRow:
    """Read the installation status, optionally applying a confirmed change first."""
    if command not in ("", "enable", "disable"):
        raise ValueError(f"Unsupported WPS command: {command}")

    config = MacWpsConfig(*bundled.key)
    expected = bundled.url if command == "enable" else None
    if command:
        config.set_url(expected)
    url = config.installed_url()
    if command and url != expected:
        raise OSError("WPS configuration changed during installation")

    installed = replace(bundled, url=url) if url else None
    return AddonRow(bundled, installed, "configured" if installed else "notInstalled")
