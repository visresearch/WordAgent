"""Open the add-in's project links in the user's desktop browser."""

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
