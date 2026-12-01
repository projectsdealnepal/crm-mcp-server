"""Run the server.

    python -m crm_mcp                     # stdio, for Claude Desktop / Cursor / Claude Code
    python -m crm_mcp --http              # remote server on http://HOST:PORT/mcp (needs CRM_API_KEY)
"""

from __future__ import annotations

import argparse
import hmac
import sys

from .config import Settings
from .seed import seed
from .server import create_server


def build_http_app(settings: Settings):
    """Streamable-HTTP app with Bearer-token auth in front of /mcp and an open /health check."""
    from starlette.middleware.base import BaseHTTPMiddleware
    from starlette.responses import JSONResponse

    if not settings.api_key:
        raise SystemExit("CRM_API_KEY must be set to run the HTTP server (see .env.example).")

    mcp = create_server(settings)

    @mcp.custom_route("/health", methods=["GET"])
    async def health(_request):  # noqa: ANN001
        return JSONResponse({"status": "ok", "read_only": settings.read_only})

    app = mcp.streamable_http_app(host=settings.host)
    expected = f"Bearer {settings.api_key}".encode()

    class ApiKeyMiddleware(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):  # noqa: ANN001
            if request.url.path == "/health":
                return await call_next(request)
            given = request.headers.get("authorization", "").encode()
            if not hmac.compare_digest(given, expected):
                return JSONResponse({"error": "unauthorized"}, status_code=401)
            return await call_next(request)

    app.add_middleware(ApiKeyMiddleware)
    return app


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="crm_mcp", description="CRM MCP server")
    parser.add_argument("--http", action="store_true", help="serve over streamable HTTP instead of stdio")
    args = parser.parse_args(argv)
    settings = Settings.from_env()
    seed(settings)  # loads demo data the first time; does nothing if the database already has customers

    if args.http:
        import uvicorn

        uvicorn.run(build_http_app(settings), host=settings.host, port=settings.port, log_level="info")
    else:
        print("crm-mcp: serving on stdio", file=sys.stderr)
        create_server(settings).run("stdio")


if __name__ == "__main__":
    main()
