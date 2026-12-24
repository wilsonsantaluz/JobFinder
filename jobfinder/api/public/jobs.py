"""Rotas públicas de vagas, facetas, empresas e redirecionamento oficial."""
import time
from contextlib import closing

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import RedirectResponse

from jobfinder.api.public import queries
from jobfinder.api.schemas import CompanyItem, FacetsResponse, JobDetail, JobListResponse
from jobfinder.api.security import COOKIE, link_ok
from jobfinder.infra.db import readonly

router = APIRouter(tags=["public"])


def _rt(request: Request):
    return request.app.state.runtime


def _current_user(rt, request: Request):
    if not rt.accounts:
        return None
    token = request.cookies.get(COOKIE, "")
    return rt.accounts.user_for(token) if token else None


def _run_job_search(
    request: Request, q: str, familia: str, nivel: str, modo: str, pais: str,
    uf: str, cidade: str, empresa: str, periodo: str, ordem: str, page: int, page_size: int,
):
    rt = _rt(request)
    now = time.time()
    f = queries.filters_from(
        q=q, familia=familia, nivel=nivel, modo=modo, pais=pais,
        uf=uf, cidade=cidade, empresa=empresa, periodo=periodo, ordem=ordem,
    )
    pg = queries.clamp_page(page)
    size = max(1, min(queries.API_MAX_PAGE_SIZE, page_size))
    user = _current_user(rt, request)
    with closing(readonly(rt.db_path)) as db:
        rows, total = queries.search(db, f, pg, now, size=size)
    ids = [r["id"] for r in rows]
    seen = rt.accounts.seen_ids(user["id"], ids) if rt.accounts and user else set()
    ncom = rt.accounts.comment_counts(ids) if rt.accounts and ids else {}
    return {
        "total": total,
        "page": pg,
        "page_size": size,
        "items": [queries.format_job_item(r, now, seen, ncom) for r in rows],
    }


@router.get("/api/v1/jobs", response_model=JobListResponse)
def list_jobs(
    request: Request,
    q: str = "", familia: str = "", nivel: str = "", modo: str = "", pais: str = "",
    uf: str = "", cidade: str = "", empresa: str = "", periodo: str = "", ordem: str = "recentes",
    page: int = Query(1, ge=1, le=400),
    page_size: int = Query(queries.PAGE_SIZE, ge=1, le=queries.API_MAX_PAGE_SIZE),
):
    return _run_job_search(request, q, familia, nivel, modo, pais, uf, cidade, empresa, periodo, ordem, page, page_size)


@router.get("/api/vagas", response_model=JobListResponse, include_in_schema=False)
def list_jobs_legacy(
    request: Request,
    q: str = "", familia: str = "", nivel: str = "", modo: str = "", pais: str = "",
    uf: str = "", cidade: str = "", empresa: str = "", periodo: str = "", ordem: str = "recentes",
    page: int = Query(1, ge=1, le=400),
):
    return _run_job_search(request, q, familia, nivel, modo, pais, uf, cidade, empresa, periodo, ordem, page, 50)


@router.get("/api/v1/jobs/{job_id}", response_model=JobDetail)
def job_detail(job_id: int, request: Request):
    rt = _rt(request)
    now = time.time()
    with closing(readonly(rt.db_path)) as db:
        row = queries.get_job(db, job_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Vaga não encontrada.")
    user = _current_user(rt, request)
    visit = None
    if rt.accounts and user:
        rt.accounts.record_view(user["id"], dict(row))
        visit_raw = rt.accounts.visit(user["id"], job_id)
        if visit_raw:
            visit = {k: visit_raw[k] for k in ("first_view", "last_view", "views", "clicked_at", "applied_at")}
    comments = []
    if rt.accounts:
        for c in rt.accounts.comments_for(job_id):
            comments.append({
                "id": c["id"],
                "user_id": c["user_id"],
                "nickname": c["nickname"],
                "body": c["body"],
                "created_at": c["created_at"],
                "is_mine": bool(user and user["id"] == c["user_id"]),
            })
    item = queries.format_job_item(row, now)
    item.update({
        "status": row["status"],
        "closed_at": row["closed_at"],
        "ats": row["ats"],
        "department": row["department"],
        "description": row["description"],
        "can_apply": link_ok(row["url"]),
        "visit": visit,
        "comments_enabled": rt.accounts is not None,
        "comments": comments,
        "comments_count": len(comments),
    })
    return item


@router.get("/api/v1/facets", response_model=FacetsResponse)
def get_facets(request: Request, uf: str = ""):
    with closing(readonly(_rt(request).db_path)) as db:
        return queries.facets(db, uf, time.time())


@router.get("/api/v1/companies", response_model=list[CompanyItem])
def get_companies(request: Request, q: str = ""):
    with closing(readonly(_rt(request).db_path)) as db:
        return queries.list_companies(db, q, time.time())


@router.get("/ir/{job_id}", include_in_schema=False)
def outbound_redirect(job_id: int, request: Request):
    rt = _rt(request)
    with closing(readonly(rt.db_path)) as db:
        row = queries.get_job(db, job_id)
    if row is None or not link_ok(row["url"]):
        raise HTTPException(status_code=404, detail="Vaga não encontrada.")
    user = _current_user(rt, request)
    if rt.accounts and user:
        rt.accounts.record_click(user["id"], dict(row))
    return RedirectResponse(url=row["url"], status_code=302)
