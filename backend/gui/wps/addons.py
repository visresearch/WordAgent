"""WPS add-in metadata and installation state shared by both installers."""

from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class WpsAddon:
    name: str
    addon_type: str
    url: str
    online: bool = True
    version: str = ""
    custom_domain: str = ""

    @property
    def key(self) -> tuple[str, str]:
        return self.name, self.addon_type

    @classmethod
    def from_config(cls, config: dict) -> WpsAddon:
        return cls(
            name=str(config.get("name") or ""),
            addon_type=str(config.get("addonType") or "wps"),
            url=str(config.get("url") or ""),
            online=str(config.get("online", "true")).lower() != "false",
            version=str(config.get("version") or ""),
            custom_domain=str(config.get("customDomain") or ""),
        )

    def matches(self, other: WpsAddon) -> bool:
        return self.online == other.online and self.url == other.url and (self.online or self.version == other.version)

    def deployment(self, command: str) -> dict:
        data = {
            "cmd": command,
            "name": self.name,
            "url": self.url,
            "addonType": self.addon_type,
            "online": "true" if self.online else "false",
        }
        if self.version:
            data["version"] = self.version
        if self.custom_domain:
            data["customDomain"] = self.custom_domain
        return data


@dataclass(frozen=True)
class AddonRow:
    addon: WpsAddon
    installed: WpsAddon | None = None
    status: str = "checking"

    @property
    def action(self) -> str:
        if self.installed is None:
            return "enable"
        return "disable" if self.addon.matches(self.installed) else "choose"


def merge_addons(bundled: WpsAddon, installed: list[WpsAddon]) -> list[AddonRow]:
    local = {addon.key: addon for addon in installed}
    bundled_local = local.pop(bundled.key, None)
    # Keep the currently published URL visible when an older configuration exists.
    if bundled_local:
        bundled = replace(bundled, custom_domain=bundled_local.custom_domain)
    return [AddonRow(bundled, bundled_local), *(AddonRow(addon, addon) for addon in local.values())]


def published_addon(host: str, port: int) -> WpsAddon:
    if host in ("0.0.0.0", "::", "localhost"):
        host = "::1" if host == "::" else "127.0.0.1"
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    return WpsAddon("wence_word_plugin", "wps", f"http://{host}:{port}/jsplugindir/")
