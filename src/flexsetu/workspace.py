"""Same-origin, offline React bundle. No file upload or business-write routes."""
from importlib.resources import files

from fastapi import APIRouter, HTTPException, Response

router = APIRouter()
_assets = files("flexsetu").joinpath("workspace_web")
_types = {"index.html": "text/html", "workspace.js": "text/javascript",
          "workspace.css": "text/css", "inter.woff2": "font/woff2", "licenses.txt": "text/plain"}


def installed():
    return all(_assets.joinpath(name).is_file() for name in _types)


@router.get("/", include_in_schema=False)
def workspace():
    if not installed():
        raise HTTPException(503, "Build the workspace with npm ci and npm run build in frontend.")
    return asset("index.html")


@router.get("/workspace/{name}", include_in_schema=False)
def asset(name: str):
    if name not in _types or not _assets.joinpath(name).is_file():
        raise HTTPException(404, "Workspace resource unavailable.")
    return Response(_assets.joinpath(name).read_bytes(), media_type=_types[name], headers={
        "Content-Security-Policy": "default-src 'self'; object-src 'none'; frame-ancestors 'none'; "
                                   "base-uri 'none'; form-action 'none'; connect-src 'self'",
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer", "Permissions-Policy": "microphone=(), camera=()",
    })
