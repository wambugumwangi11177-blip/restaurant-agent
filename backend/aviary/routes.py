"""Separate public demo. No session, client selector, database or mutation routes."""

from pathlib import Path
from functools import lru_cache
import gzip, json
from fastapi import APIRouter, Request, Response

router = APIRouter(include_in_schema=False)
root = Path(__file__).parent
headers = {
    "X-Robots-Tag": "noindex",
    "Cache-Control": "public,max-age=60",
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src data:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
}


@lru_cache(maxsize=1)
def payload():
    from .engine import build
    from .learning import enrich

    data = build()
    enrich(data)

    raw = json.dumps(
        data, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode()
    return raw, gzip.compress(raw, compresslevel=5)


@router.get("/aviary")
@router.get("/aviary/")
def home():
    return Response(
        (root / "index.html").read_bytes(), media_type="text/html", headers=headers
    )


@router.get("/aviary/app.css")
def style():
    return Response(
        (root / "app.css").read_bytes(), media_type="text/css", headers=headers
    )


@router.get("/aviary/app.js")
def script():
    return Response(
        (root / "app.js").read_bytes(),
        media_type="application/javascript",
        headers=headers,
    )


@router.get("/aviary/data")
def sample(request: Request):
    raw, compressed = payload()
    h = {**headers, "Vary": "Accept-Encoding"}
    if "gzip" in request.headers.get("accept-encoding", ""):
        raw = compressed
        h["Content-Encoding"] = "gzip"
    return Response(raw, media_type="application/json", headers=h)


@router.get("/aviary/ideas")
def ideas():
    from .creative import suggestion

    return suggestion(payload)


@router.get("/aviary/stock-ideas")
def stock_ideas():
    from .creative import stock_suggestion

    return stock_suggestion(payload)
