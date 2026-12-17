"""The site API's web app. Run it from src/api with src/admin on the path:

    PYTHONPATH=../admin uvicorn site_api.main:app --port 8100
"""

from __future__ import annotations

from datetime import datetime

from fastapi import Depends, FastAPI, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.publishing import india_now
from site_api import composer, sitemap
from site_api.config import get_settings
from site_api.contract import ComposeResponse, ErrorResponse, SitemapResponse, compose_schema, sitemap_schema
from site_api.db import get_db
from site_api.intent import IntentProvider, NoIntent

RESERVED = {"path", "visit_id", "q", "page"}   # every other query parameter is a listing filter

app = FastAPI(title="NatyaSutra site API", version="1", docs_url="/api/docs", openapi_url="/api/openapi.json",
              redoc_url=None)
if get_settings().cors_origins:
    app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origins, allow_methods=["GET"],
                       allow_headers=["*"])


def get_intent_provider() -> IntentProvider:
    return NoIntent()


def get_now() -> datetime:
    """The time pages are built for: India time, as publish dates are stored (app/publishing.py)."""
    return india_now()


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/compose", response_model=ComposeResponse, response_model_exclude_none=False,
         responses={404: {"model": ErrorResponse}})
def compose(request: Request, response: Response,
            path: str = Query(..., min_length=1, max_length=500, description="The page's address, e.g. /classes/x"),
            visit_id: str | None = Query(None, max_length=64),
            q: str | None = Query(None, max_length=200, description="Search words (the search page)"),
            page: int = Query(1, ge=1, le=composer.MAX_PAGE, description="A listing's page"),
            db: Session = Depends(get_db), intent: IntentProvider = Depends(get_intent_provider),
            now: datetime = Depends(get_now)):
    filters = {k: v for k, v in request.query_params.items() if k not in RESERVED}
    settings = get_settings()
    try:
        result = composer.compose(db, path, intent_provider=intent, now=now,
                                  media_base_url=settings.media_base_url, visit_id=visit_id,
                                  request=composer.Request(search=q, page=page, filters=filters))
    except composer.NotFound:
        return JSONResponse({"detail": "Page not found"}, status_code=404,
                            headers={"Cache-Control": f"public, max-age={settings.cache_seconds}"})
    if visit_id:
        response.headers["Cache-Control"] = "private, no-store"
    else:
        response.headers["Cache-Control"] = f"public, max-age={settings.cache_seconds}"
    return result


@app.get("/api/compose/schema")
def schema() -> dict:
    """The response's JSON Schema, for the website's types."""
    return compose_schema()


@app.get("/api/sitemap", response_model=SitemapResponse)
def site_map(response: Response, db: Session = Depends(get_db), now: datetime = Depends(get_now)):
    """Every page a search engine may list: the paths the website's sitemap.xml is made from."""
    response.headers["Cache-Control"] = f"public, max-age={get_settings().cache_seconds}"
    return sitemap.build(db, now)


@app.get("/api/sitemap/schema")
def site_map_schema() -> dict:
    return sitemap_schema()
