"""Serving the built frontend from the API's own origin, and the HTTP headers every
response carries.

**One origin.** In production the API also serves the compiled React app (``npm run
build`` output, ``POKERLAB_STATIC_DIR``), so the browser talks to a single origin: no
CORS, no second server, and the Content Security Policy can say ``'self'`` for
everything. ``/api/...`` is always the API: an unknown API path is a JSON ``404``, never
the app's HTML. Files that exist are served as they are; hashed build assets
(``/assets/...``) are cached for a year, because a new build gives them new names.
``index.html`` is revalidated on every load, so a deploy reaches browsers at once. Any
other path without a file extension gets ``index.html`` (the app has no client-side
routes today, but a bookmarked or reloaded path should still open it); a missing file
*with* an extension is a ``404``, so a missing script is not answered with HTML.

**Headers.** :class:`SecurityHeaders` adds, to every response:

* a Content Security Policy that allows scripts, styles, fonts and requests only from
  this origin (images also from ``data:`` URLs, which the stylesheet uses). The app needs
  nothing else: fonts are bundled, sounds are synthesised, and there are no inline
  scripts. React's ``style={...}`` props set styles through the DOM, which the policy
  allows. The browser refuses to run anything injected into the page, which matters
  because the client and profile keys live in local storage;
* ``frame-ancestors 'none'`` and ``X-Frame-Options: DENY`` (no clickjacking),
  ``X-Content-Type-Options: nosniff``, ``Referrer-Policy: no-referrer``, a
  ``Permissions-Policy`` that turns off camera, microphone and location, and
  ``Cross-Origin-Opener-Policy: same-origin``;
* ``Cache-Control: no-store`` on API responses, which carry private game state.

HTTPS-only headers (HSTS) are set by the reverse proxy, which knows the site is served
over HTTPS (see ``deploy/caddy/Caddyfile``).
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self'",
        "img-src 'self' data:",
        "font-src 'self'",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)

# The interactive API docs (/docs, /redoc) load Swagger UI / ReDoc from a CDN and use an
# inline script; they get this looser policy, and nothing else does.
DOCS_CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net",
        "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com",
        "img-src 'self' data: https://fastapi.tiangolo.com",
        "font-src 'self' https://fonts.gstatic.com",
        "worker-src 'self' blob:",
        "connect-src 'self'",
        "object-src 'none'",
        "frame-ancestors 'none'",
    ]
)
DOCS_PATHS = ("/docs", "/redoc")

HEADERS: list[tuple[bytes, bytes]] = [
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=(), payment=(), usb=()"),
    (b"cross-origin-opener-policy", b"same-origin"),
]

ASSET_CACHE = "public, max-age=31536000, immutable"


def error_headers() -> dict[str, str]:
    """The headers for a 500 response: Starlette sends those from outside the middleware
    stack, so the error handler adds them itself."""
    h = {k.decode(): v.decode() for k, v in HEADERS}
    return {**h, "content-security-policy": CSP, "cache-control": "no-store"}


class SecurityHeaders:
    """ASGI middleware adding the headers above to every HTTP response (a plain ASGI
    wrapper rather than ``BaseHTTPMiddleware``, so streamed responses such as the CSV
    export pass through untouched)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path: str = scope.get("path", "")
        csp = DOCS_CSP if path.startswith(DOCS_PATHS) else CSP
        api = path.startswith("/api/") or path == "/api"

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                present = {k.lower() for k, _ in headers}
                extra = [*HEADERS, (b"content-security-policy", csp.encode())]
                if api:
                    extra.append((b"cache-control", b"no-store"))
                headers += [(k, v) for k, v in extra if k not in present]
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)


def mount_frontend(app: FastAPI, directory: str | Path) -> None:
    """Serve the built app in ``directory`` (which must contain ``index.html``). Call
    this after every API route is registered: the catch-all route must come last."""
    root = Path(directory).resolve()
    index = root / "index.html"
    if not index.is_file():
        raise RuntimeError(f"No built frontend in {root} (index.html is missing)")

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def frontend(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        if path:
            candidate = (root / path).resolve()
            # resolve() follows "..", so this also refuses paths outside the build.
            if candidate.is_relative_to(root) and candidate.is_file():
                cache = ASSET_CACHE if path.startswith("assets/") else "no-cache"
                return FileResponse(candidate, headers={"Cache-Control": cache})
            if "." in path.rsplit("/", 1)[-1]:
                raise HTTPException(status_code=404, detail="Not Found")
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
