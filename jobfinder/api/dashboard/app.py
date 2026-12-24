"""Fábrica da aplicação FastAPI do painel interno (somente leitura, loopback)."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from jobfinder import paths
from jobfinder.api.dashboard.routes import build_dashboard_router
from jobfinder.api.security import apply_security_headers
from jobfinder.api.seo import render_spa_html

DASHBOARD_ROUTES = ("", "companies", "careers", "jobs", "boards", "queue")


def create_dashboard_app(db_path: str | Path, dist_dir: str | Path | None = None) -> FastAPI:
    resolved_dist = Path(dist_dir) if dist_dir is not None else paths.WEB_DIST_DIR
    dist = resolved_dist if resolved_dist.is_dir() else None
    app = FastAPI(title="JobFinder Dashboard API", version="1.0.0", docs_url="/docs", redoc_url=None)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        try:
            response = await call_next(request)
        except sqlite3.Error:
            response = JSONResponse({"detail": "Database unavailable or query invalid"}, status_code=503)
        path = request.url.path
        if path in ("/docs", "/openapi.json"):
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("Referrer-Policy", "same-origin")
        elif not path.startswith("/assets/") and path != "/brand.svg":
            is_html = "text/html" in response.headers.get("content-type", "")
            apply_security_headers(response, is_html=is_html, private=True)
        else:
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
        return response

    @app.get("/brand.svg", include_in_schema=False)
    def brand_svg():
        return FileResponse(paths.BRAND_SVG, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=3600"})

    app.include_router(build_dashboard_router(str(db_path)))

    if dist and (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=str(dist / "assets")), name="dashboard-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_dashboard(full_path: str):
        if full_path.startswith(("api/", "assets/")):
            raise HTTPException(status_code=404, detail="Not found")
        if full_path not in DASHBOARD_ROUTES:
            html = render_spa_html(dist, "dashboard.html", title="Não encontrado — JobFinder Dashboard")
            return HTMLResponse(html, status_code=404)
        html = render_spa_html(dist, "dashboard.html", title="JobFinder — Painel de Operação")
        return HTMLResponse(html, status_code=200)

    return app
