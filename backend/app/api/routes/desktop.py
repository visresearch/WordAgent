"""Desktop integrations for the office add-ins."""

import re
import webbrowser
from urllib.parse import quote

from fastapi import APIRouter, Body, HTTPException, Request

router = APIRouter()

_REPO = "https://github.com/visresearch/WordAgent"
_DOCS = "https://visresearch.github.io/WordAgent/"
_PROJECT_LINKS = {
    _REPO,
    f"{_REPO}/issues",
    _DOCS,
    f"{_DOCS}guide/about.html#qq-交流群",
    f"{_DOCS}guide/sponsor.html",
    f"{_DOCS}guide/how-to-ask.html",
}
_LOCAL_ORIGIN = re.compile(r"https?://(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]+)?")


@router.post("/desktop/open-project-link")
def open_project_link(request: Request, url: str = Body(embed=True)):
    if not request.client or request.client.host not in {"127.0.0.1", "::1"}:
        raise HTTPException(403, "Local desktop access required")
    if not _LOCAL_ORIGIN.fullmatch(request.headers.get("origin", "")):
        raise HTTPException(403, "Local add-in origin required")
    if url not in _PROJECT_LINKS:
        raise HTTPException(400, "Unknown project link")
    if not webbrowser.open_new_tab(quote(url, safe=":/#")):
        raise HTTPException(503, "Could not open the system browser")
    return {"opened": True}


@router.get("/desktop/wps-theme")
def wps_theme():
    """Read the active WPS user's skin in WPS versions with a native settings profile."""
    from PySide6.QtCore import QSettings

    settings = QSettings("Kingsoft", "Office")
    settings.sync()  # Import changes made by the running WPS process.
    settings.beginGroup("6.0/plugins/kskincenter")
    if str(settings.value("followSystem", "")).lower() in {"true", "1"}:
        return {"scheme": None, "followSystem": True}
    user = settings.value("users/curId", "")
    skin = str(settings.value(f"users/{user}/wpsoffice/lastSkin", "")).lower()
    if "dark" in skin or "black" in skin:
        return {"scheme": "dark"}
    if "light" in skin or "white" in skin:
        return {"scheme": "light"}
    return {"scheme": None}
