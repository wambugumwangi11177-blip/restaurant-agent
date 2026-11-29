"""Block founder accounts from mutating restaurant APIs (read-only except founder console)."""
from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

import jwt
from jwt.exceptions import PyJWTError

import auth

_WRITE = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_ALLOW_PREFIXES = (
    "/api/v1/auth/",
    "/api/v1/founder/",
    "/api/v1/notifications/",
)


def _founder_may_mutate(path: str) -> bool:
    if not path.startswith("/api/v1/admin/platform/restaurants/"):
        return False
    return "/import/" in path or path.endswith("/import/template")


class FounderReadOnlyMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.method.upper() not in _WRITE:
            return await call_next(request)
        path = request.url.path or ""
        if any(path.startswith(p) for p in _ALLOW_PREFIXES):
            return await call_next(request)
        header = request.headers.get("Authorization") or ""
        if not header.lower().startswith("bearer "):
            return await call_next(request)
        token = header.split(" ", 1)[1].strip()
        if not token:
            return await call_next(request)
        try:
            payload = jwt.decode(token, auth.SECRET_KEY, algorithms=[auth.ALGORITHM])
        except PyJWTError:
            return await call_next(request)
        if payload.get("founder") and not _founder_may_mutate(path):
            return JSONResponse(
                status_code=403,
                content={"detail": "Founder accounts are read-only."},
            )
        return await call_next(request)