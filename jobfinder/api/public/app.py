"""Fábrica da aplicação FastAPI do portal público (API /api/v1 + SEO + SPA React/MUI)."""
from __future__ import annotations

import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from jobfinder import accounts as acc, paths
from jobfinder.api.public import account as account_routes
from jobfinder.api.public import auth as auth_routes
from jobfinder.api.public import profile as profile_routes
from jobfinder.api.public import jobs as jobs_routes
from jobfinder.api.public import queries
from jobfinder.api.security import PROJECT_URL, PUBLIC_URL, apply_security_headers, client_ip
from jobfinder.api.seo import build_atom_feed, build_job_json_ld, build_robots, build_sitemap, render_spa_html
from jobfinder.infra.db import readonly
from jobfinder.infra.rate_limit import Limiter
from jobfinder.infra.turnstile import turnstile_verify


@dataclass(slots=True)
class PublicRuntime:
    db_path: str
    trust_proxy: bool
    accounts: Any
    secure_cookies: bool
    turnstile: dict[str, str] | None
    verify: Any
    public_url: str
    limiter: Limiter
    dist_dir: Path | None
    owners: frozenset = frozenset()


def _is_private_path(path: str) -> bool:
    return (
        path.startswith(("/api/v1/auth", "/api/v1/account", "/api/v1/me", "/ir/", "/sobre-mim", "/wilson.jpg"))
        or path in ("/entrar", "/cadastro", "/recuperar", "/conta", "/conta/perfil", "/health")
        or path.startswith("/api/v1/comments")
        or path.endswith(("/applied", "/comments"))
    )


def _register_meta_routes(app: FastAPI, rt: PublicRuntime) -> None:
    @app.get("/health", include_in_schema=False)
    def health():
        try:
            with closing(readonly(rt.db_path)) as db:
                db.execute("SELECT 1 FROM postings LIMIT 1").fetchone()
            return JSONResponse({"status": "ok"}, status_code=200)
        except sqlite3.Error:
            return JSONResponse({"status": "unavailable"}, status_code=503)

    @app.get("/brand.svg", include_in_schema=False)
    def brand_svg():
        return FileResponse(paths.BRAND_SVG, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=3600"})

    @app.get("/sobre-mim", include_in_schema=False)
    def legacy_author():
        return RedirectResponse(url=PROJECT_URL, status_code=301)

    @app.get("/wilson.jpg", include_in_schema=False)
    def legacy_photo():
        return Response("Imagem removida.", status_code=410, media_type="text/plain; charset=utf-8")

    @app.get("/robots.txt", include_in_schema=False)
    def robots():
        return Response(build_robots(rt.public_url), media_type="text/plain; charset=utf-8")

    @app.get("/sitemap.xml", include_in_schema=False)
    def sitemap():
        with closing(readonly(rt.db_path)) as db:
            xml = build_sitemap(db, time.time(), rt.public_url)
        return Response(xml, media_type="application/xml; charset=utf-8")

    @app.get("/feed.xml", include_in_schema=False)
    def atom_feed(
        q: str = "", familia: str = "", nivel: str = "", modo: str = "",
        pais: str = "", uf: str = "", cidade: str = "", empresa: str = "", periodo: str = "",
    ):
        now = time.time()
        f = queries.filters_from(
            q=q, familia=familia, nivel=nivel, modo=modo,
            pais=pais, uf=uf, cidade=cidade, empresa=empresa, periodo=periodo, ordem="recentes",
        )
        with closing(readonly(rt.db_path)) as db:
            rows, _ = queries.search(db, f, 1, now, size=50)
        return Response(build_atom_feed(rows, now, queries.place), media_type="application/atom+xml; charset=utf-8")


def _register_spa_routes(app: FastAPI, rt: PublicRuntime) -> None:
    if rt.dist_dir and (rt.dist_dir / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=str(rt.dist_dir / "assets")), name="spa-assets")

    @app.get("/vaga/{job_id}", include_in_schema=False)
    def spa_job_detail(job_id: int):
        canonical = f"{rt.public_url}/vaga/{job_id}"
        with closing(readonly(rt.db_path)) as db:
            row = queries.get_job(db, job_id)
        if row is None:
            html = render_spa_html(rt.dist_dir, title="Vaga não encontrada — JobFinder", canonical_url=canonical)
            return HTMLResponse(html, status_code=404)
        data = dict(row)
        title = f"{data['title']} — {data['company']} | JobFinder"
        desc = f"{data['title']} em {data['company']} ({data.get('location') or 'local não informado'})."
        json_ld = build_job_json_ld(data, canonical)
        html = render_spa_html(rt.dist_dir, title=title, description=desc, canonical_url=canonical, json_ld=json_ld)
        return HTMLResponse(html, status_code=200)

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_catch_all(full_path: str):
        if full_path.startswith(("api/", "ir/", "assets/")):
            raise HTTPException(status_code=404, detail="Not found")
        titles = {
            "": "JobFinder — Vagas de tecnologia",
            "empresas": "Empresas — JobFinder",
            "sobre": "Como funciona — JobFinder",
            "privacidade": "Privacidade e termos — JobFinder",
            "entrar": "Entrar — JobFinder",
            "cadastro": "Criar conta — JobFinder",
            "recuperar": "Recuperar acesso — JobFinder",
            "conta": "Minha conta — JobFinder",
            "conta/perfil": "Perfil mestre — JobFinder",
        }
        if full_path not in titles:
            html = render_spa_html(rt.dist_dir, title="Página não encontrada — JobFinder")
            return HTMLResponse(html, status_code=404)
        canonical = f"{rt.public_url}/{full_path}" if full_path else f"{rt.public_url}/"
        html = render_spa_html(rt.dist_dir, title=titles[full_path], canonical_url=canonical)
        return HTMLResponse(html, status_code=200)


def create_public_app(
    db_path: str | Path,
    trust_proxy: bool = False,
    per_minute: int = 120,
    users_db: str | Path | None = None,
    secure_cookies: bool = True,
    register_per_hour: int = 10,
    turnstile: dict[str, str] | None = None,
    verify=None,
    public_url: str = PUBLIC_URL,
    dist_dir: str | Path | None = None,
    owners=frozenset(),
) -> FastAPI:
    resolved_dist = Path(dist_dir) if dist_dir is not None else paths.WEB_DIST_DIR
    rt = PublicRuntime(
        db_path=str(db_path),
        trust_proxy=trust_proxy,
        accounts=acc.Accounts(users_db, register_per_hour=register_per_hour) if users_db else None,
        secure_cookies=secure_cookies,
        turnstile=turnstile,
        verify=verify or turnstile_verify,
        public_url=public_url.rstrip("/"),
        limiter=Limiter(per_minute),
        dist_dir=resolved_dist if resolved_dist.is_dir() else None,
        owners=frozenset(owners),
    )
    app = FastAPI(title="JobFinder API", version="1.0.0", docs_url="/docs", redoc_url=None)
    app.state.runtime = rt

    @app.middleware("http")
    async def security_and_rate_limit(request: Request, call_next):
        path = request.url.path
        skip_limit = path in ("/health", "/brand.svg") or path.startswith("/assets/")
        if not skip_limit and not rt.limiter.allow(client_ip(request, rt.trust_proxy)):
            resp = Response("Muitas requisições. Tente novamente em instantes.", status_code=429, headers={"Retry-After": "30"})
            apply_security_headers(resp, is_html=False, private=True)
            return resp
        try:
            response = await call_next(request)
        except sqlite3.Error:
            response = JSONResponse({"detail": "Serviço temporariamente indisponível."}, status_code=503, headers={"Retry-After": "60"})
        ctype = response.headers.get("content-type", "")
        is_html = "text/html" in ctype or path in ("/docs", "/openapi.json")
        private = _is_private_path(path) or bool(request.cookies.get("jf_session")) or response.status_code != 200
        if path in ("/docs", "/openapi.json"):
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("Referrer-Policy", "same-origin")
        elif not path.startswith("/assets/") and path != "/brand.svg":
            apply_security_headers(response, is_html=is_html, private=private, turnstile_enabled=bool(rt.turnstile))
        else:
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
        return response

    _register_meta_routes(app, rt)
    app.include_router(jobs_routes.router)
    app.include_router(auth_routes.router)
    app.include_router(account_routes.router)
    app.include_router(profile_routes.router)
    _register_spa_routes(app, rt)
    return app
