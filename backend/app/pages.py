"""Sends the built React pages, so that pages and API have one address.

Only for a server (SERVE_PAGES=true). On the PC, Vite does this.
"""

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import FileResponse

from app.config import PROJECT_ROOT

FOLDER = PROJECT_ROOT / "frontend" / "dist"
HEADERS = {
    # Only our own programs, styles, fonts and files. blob: is for previews.
    "Content-Security-Policy": "default-src 'self'; font-src 'self' data:; "
    "img-src 'self' data: blob:; media-src 'self' blob:; "
    "style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'",
    "Cache-Control": "no-cache",  # asks each time whether there is a new version
}
# The names of these files change with their content.
FOREVER = {"Cache-Control": "public, max-age=31536000, immutable"}

router = APIRouter(include_in_schema=False)


@router.get("/{path:path}")
def page(path: str) -> FileResponse:
    if path == "api" or path.startswith("api/"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    file = (FOLDER / path).resolve()
    if file.is_relative_to(FOLDER.resolve()) and file.is_file():
        is_asset = path.startswith("assets/")
        return FileResponse(file, headers=HEADERS | (FOREVER if is_asset else {}))
    if path.startswith("assets/"):  # an older version of the pages
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    # Every other address belongs to React, which also has the "not found" page.
    return FileResponse(FOLDER / "index.html", headers=HEADERS)
