"""HTTP client for the local WPS add-in deployment service."""

import base64
import json
from dataclasses import replace
from xml.etree import ElementTree

import httpx

from .addons import AddonRow, WpsAddon, merge_addons

RELAY_URL = "http://127.0.0.1:58890"
RELAY_PROTOCOL = "ksoWPSCloudSvr://start=RelayHttpServer"
DEPLOY_ENDPOINT = "/deployaddons/runParams"


class WpsRelayError(Exception):
    """The WPS relay returned an invalid response or rejected an operation."""


class WpsRelayUnavailableError(WpsRelayError):
    """The relay or its subserver has not started yet."""


class WpsDeploymentUnavailableError(WpsRelayError):
    """The relay cannot deliver deployment requests to WPS."""


# A cancellation or read timeout can mean WPS already handled the request.
DEPLOYMENT_UNAVAILABLE = (
    httpx.ConnectError,
    httpx.ConnectTimeout,
    WpsRelayUnavailableError,
    WpsDeploymentUnavailableError,
)


class WpsRelay:
    """The same single-user publish protocol used by the old publish.html."""

    def __init__(self, client: httpx.Client):
        self.client = client

    def _post(self, endpoint: str, payload: bytes = b"", *, timeout=3) -> httpx.Response:
        response = self.client.post(endpoint, content=payload, timeout=timeout)
        if response.status_code != 200:
            if "Subserver not available." in response.text:
                raise WpsRelayUnavailableError(response.text[:160])
            if endpoint == DEPLOY_ENDPOINT and (
                response.status_code in (404, 405, 501)
                or (response.status_code == 406 and "Failed to send message to WPS" in response.text)
            ):
                raise WpsDeploymentUnavailableError(f"HTTP {response.status_code}: {response.text[:160]}")
            raise WpsRelayError(f"HTTP {response.status_code}: {response.text[:160]}")
        return response

    @staticmethod
    def _encode(data: dict) -> bytes:
        # WPS expects a base64-encoded UTF-8 JSON string, as sent by the publish SDK.
        return base64.b64encode(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

    def version(self) -> str:
        version = self._post("/version", b"{}").text.strip()
        if not version or not version[0].isdigit():
            raise WpsRelayError(version or "Empty WPS relay version")
        return version

    def list_addons(self) -> list[WpsAddon]:
        response = self._post("/publishlist")
        if not response.text.strip():
            return []
        result = response.json()
        if result is None:
            return []
        if not isinstance(result, list):
            raise WpsRelayError("Invalid WPS add-in list")
        return [
            WpsAddon.from_config(item)
            for item in result
            if isinstance(item, dict) and item.get("name") and str(item.get("enable", "true")).lower() != "false"
        ]

    def verify(self, addon: WpsAddon) -> str:
        if not addon.url:
            return "invalid"
        url = addon.url.rstrip("/") + "/ribbon.xml" if addon.online else addon.url
        data = self._encode({"method": "get", "url": url, "data": ""})
        try:
            content = self._post("/redirect/runParams", data, timeout=5).content
        except httpx.TimeoutException:
            return "timeout"
        except (httpx.HTTPError, WpsRelayError):
            return "invalid"
        if not addon.online:
            return "valid" if content.startswith(b"7z") else "invalid"
        try:
            root = ElementTree.fromstring(content)
        except ElementTree.ParseError:
            return "invalid"
        return "valid" if root.tag.rsplit("}", 1)[-1] == "customUI" else "invalid"

    def load_rows(self, bundled: WpsAddon) -> list[AddonRow]:
        self.version()
        rows = merge_addons(bundled, self.list_addons())
        return [replace(row, status=self.verify(row.addon)) for row in rows]

    def deploy(self, command: str, addon: WpsAddon | None = None) -> None:
        data = addon.deployment(command) if addon is not None else {"cmd": command}
        # WPS owns the trust/install dialog; its response can wait for the user.
        # A read timeout must not automatically resend a deployment command.
        response = self._post(DEPLOY_ENDPOINT, self._encode(data), timeout=httpx.Timeout(180, connect=3))
        if response.text.strip() not in ("OK", ""):
            raise WpsRelayError(response.text[:160])
