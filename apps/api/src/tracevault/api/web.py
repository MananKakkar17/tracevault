"""Serves the built web app from the same server as the API.

One address means the session cookie (SameSite=Strict) just works, there is nothing to proxy,
and the free host only has to run one service.
"""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

LONG = "public, max-age=31536000, immutable"  # file names contain a hash of their content
SHORT = "public, max-age=300"


def serve_web(app: FastAPI, directory: Path) -> None:
    root = directory.resolve()
    index = root / "index.html"
    if not index.is_file():
        raise SystemExit(f"The web app is not built: {index} is missing (run npm run build).")

    # Registered last, so every /api route wins.
    @app.get("/{path:path}", include_in_schema=False)
    def page(path: str):
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "Not found.")
        target = (root / path).resolve()
        if path and target.is_file() and target.is_relative_to(root):
            cache = LONG if target.parent.name == "assets" else SHORT
            return FileResponse(target, headers={"Cache-Control": cache})
        # Any other address is a page of the app, which the browser draws itself.
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
