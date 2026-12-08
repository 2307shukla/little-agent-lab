"""Serve the website from the API itself, so the hosted demo is one Python service.

Turned on by FRONTEND_DIR (the folder holding the website's static export, `next build` with
STATIC_EXPORT=1). Locally it is unset and nothing changes: the website runs on its own.

The browser uses /api/... for every API call (see frontend/app/page.tsx), so:
  /api/<path>  -> the API route /<path>
  /login       -> /auth/login,  /logout -> /auth/logout
  any other GET that matches a file of the export (/, /agents, /_next/..., /icon.svg) -> that file
Everything else goes to the API untouched.
"""
import mimetypes
import os
from pathlib import Path

ALIASES = {"/login": "/auth/login", "/logout": "/auth/logout"}


class FrontendMiddleware:
    def __init__(self, app, directory: str):
        self.app = app
        self.root = Path(directory).resolve()

    def find(self, path: str) -> Path | None:
        relative = path.strip("/")
        candidates = [relative, f"{relative}.html", f"{relative}/index.html"] if relative else ["index.html"]
        for name in candidates:
            file = (self.root / name).resolve()
            if file.is_file() and self.root in file.parents:  # never serve outside the export
                return file
        return None

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"]
        if path == "/api" or path.startswith("/api/"):
            inner = path[4:] or "/"
            scope = {**scope, "path": inner, "raw_path": inner.encode()}
            return await self.app(scope, receive, send)
        if path in ALIASES:
            scope = {**scope, "path": ALIASES[path], "raw_path": ALIASES[path].encode()}
            return await self.app(scope, receive, send)
        if scope["method"] in ("GET", "HEAD") and path != "/health":
            file = self.find(path)
            if file is not None:
                return await self.send_file(file, scope, send)
        return await self.app(scope, receive, send)

    async def send_file(self, file: Path, scope, send):
        body = file.read_bytes()
        kind = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        if kind.startswith("text/") or kind in ("application/javascript", "application/json"):
            kind += "; charset=utf-8"
        # Hashed build assets never change; pages must be re-checked so a new deploy shows up.
        cache = "public, max-age=31536000, immutable" if "/_next/static/" in file.as_posix() else "no-cache"
        await send({"type": "http.response.start", "status": 200, "headers": [
            (b"content-type", kind.encode()),
            (b"content-length", str(len(body)).encode()),
            (b"cache-control", cache.encode()),
        ]})
        await send({"type": "http.response.body", "body": b"" if scope["method"] == "HEAD" else body})


def install(app) -> None:
    directory = os.getenv("FRONTEND_DIR", "").strip()
    if directory and Path(directory).is_dir():
        app.add_middleware(FrontendMiddleware, directory=directory)
        print(f"Serving the website from {directory}")
