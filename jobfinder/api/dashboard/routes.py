"""Rotas JSON somente leitura do painel interno de operação."""
import sqlite3
from contextlib import closing

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from jobfinder.api.dashboard import ai_queries, queries
from jobfinder.api.schemas import DashboardPageResponse
from jobfinder.infra.db import readonly


def build_dashboard_router(db_path: str) -> APIRouter:
    router = APIRouter(tags=["dashboard"])

    @router.get("/health", include_in_schema=False)
    def health():
        try:
            with closing(readonly(db_path)) as db:
                db.execute("SELECT 1 FROM companies LIMIT 1").fetchone()
            return JSONResponse({"status": "ok"}, status_code=200)
        except sqlite3.Error:
            return JSONResponse({"status": "unavailable"}, status_code=503)

    @router.get("/api/metrics")
    def get_metrics():
        with closing(readonly(db_path)) as db:
            return queries.metrics(db)

    @router.get("/api/v1/dashboard/overview")
    def overview():
        with closing(readonly(db_path)) as db:
            return {
                "metrics": queries.metrics(db),
                "cycles": queries.recent_cycles(db),
                "labels": queries.LABELS,
            }

    @router.get("/api/v1/dashboard/ai")
    def ai():
        with closing(readonly(db_path)) as db:
            return ai_queries.ai_overview(db)

    @router.get("/api/v1/dashboard/companies", response_model=DashboardPageResponse)
    def companies(q: str = "", state: str = "", page: int = Query(1, ge=1, le=100000)):
        with closing(readonly(db_path)) as db:
            return queries.list_companies(db, q, state, page)

    @router.get("/api/v1/dashboard/careers", response_model=DashboardPageResponse)
    def careers(q: str = "", state: str = "", page: int = Query(1, ge=1, le=100000)):
        with closing(readonly(db_path)) as db:
            return queries.list_careers(db, q, state, page)

    @router.get("/api/v1/dashboard/jobs", response_model=DashboardPageResponse)
    def jobs(q: str = "", state: str = "", page: int = Query(1, ge=1, le=100000)):
        with closing(readonly(db_path)) as db:
            return queries.list_jobs(db, q, state, page)

    @router.get("/api/v1/dashboard/boards", response_model=DashboardPageResponse)
    def boards(q: str = "", state: str = "", page: int = Query(1, ge=1, le=100000)):
        with closing(readonly(db_path)) as db:
            return queries.list_boards(db, q, state, page)

    @router.get("/api/v1/dashboard/queue", response_model=DashboardPageResponse)
    def queue(q: str = "", state: str = "", page: int = Query(1, ge=1, le=100000)):
        with closing(readonly(db_path)) as db:
            return queries.list_queue(db, q, state, page)

    return router
