"""Rotas autenticadas de conta, histórico, exportação LGPD, candidaturas e comentários."""
import json
import time
from contextlib import closing

from fastapi import APIRouter, HTTPException, Query, Request, Response

from jobfinder import accounts as acc
from jobfinder.api.public.queries import PAGE_SIZE, get_job
from jobfinder.api.schemas import (
    AppliedRequest,
    CommentCreateRequest,
    CommentReportRequest,
    DeleteAccountRequest,
    HistoryResponse,
    NicknameRequest,
)
from jobfinder.api.security import COOKIE, clear_session_cookie, require_csrf
from jobfinder.infra.db import readonly
from jobfinder.ingestion.ats import VISIBLE_WINDOW

router = APIRouter(tags=["account"])


def _rt(request: Request):
    return request.app.state.runtime


def _require_user(rt, request: Request, *, check_csrf: bool = False):
    if not rt.accounts:
        raise HTTPException(status_code=404, detail="Contas desativadas nesta instância.")
    token = request.cookies.get(COOKIE, "")
    user = rt.accounts.user_for(token) if token else None
    if not user:
        raise HTTPException(status_code=401, detail="Faça login para continuar.")
    if check_csrf:
        require_csrf(request, rt.accounts, token, rt.trust_proxy, rt.public_url)
    return token, user


@router.get("/api/v1/account/history", response_model=HistoryResponse)
def account_history(request: Request, aba: str = "", page: int = Query(1, ge=1, le=400)):
    rt = _rt(request)
    _, user = _require_user(rt, request)
    only = aba == "candidaturas"
    now = time.time()
    rows, total = rt.accounts.history(user["id"], only, PAGE_SIZE, (page - 1) * PAGE_SIZE)
    live = {}
    if rows:
        marks = ",".join("?" for _ in rows)
        with closing(readonly(rt.db_path)) as db:
            for r in db.execute(f"SELECT id,status,last_seen FROM postings WHERE id IN ({marks})", [r["posting_id"] for r in rows]):
                live[r["id"]] = r
    items = []
    for r in rows:
        job = live.get(r["posting_id"])
        st = "open" if job and job["status"] == "open" and now - job["last_seen"] < VISIBLE_WINDOW else "closed" if job else "removed"
        items.append({
            "posting_id": r["posting_id"],
            "title": r["title"],
            "company": r["company"],
            "location": r["location"],
            "url": r["url"],
            "first_view": r["first_view"],
            "last_view": r["last_view"],
            "views": r["views"],
            "clicked_at": r["clicked_at"],
            "applied_at": r["applied_at"],
            "status": st,
        })
    return {"total": total, "page": page, "page_size": PAGE_SIZE, "counts": rt.accounts.counts(user["id"]), "items": items}


@router.get("/api/v1/account/export")
def account_export(request: Request):
    rt = _rt(request)
    _, user = _require_user(rt, request)
    data = json.dumps(rt.accounts.export(user["id"]), ensure_ascii=False, indent=1)
    return Response(
        content=data,
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="meus-dados-jobfinder.json"'},
    )


@router.patch("/api/v1/account/nickname")
def update_nickname(payload: NicknameRequest, request: Request):
    rt = _rt(request)
    _, user = _require_user(rt, request, check_csrf=True)
    nick = " ".join(payload.nickname.split())[:40]
    try:
        rt.accounts.set_nickname(user["id"], nick)
    except acc.AccountError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return {"ok": True, "nickname": nick}


@router.delete("/api/v1/account")
def delete_account(payload: DeleteAccountRequest, request: Request, response: Response):
    rt = _rt(request)
    _, user = _require_user(rt, request, check_csrf=True)
    if not rt.accounts.delete_user(user["id"], payload.password):
        raise HTTPException(status_code=403, detail="Senha incorreta. A conta não foi excluída.")
    clear_session_cookie(response, rt.secure_cookies)
    return {"ok": True, "csrf_token": rt.accounts.csrf_anonymous()}


@router.post("/api/v1/jobs/{job_id}/applied")
def set_job_applied(job_id: int, payload: AppliedRequest, request: Request):
    rt = _rt(request)
    _, user = _require_user(rt, request, check_csrf=True)
    if rt.accounts.visit(user["id"], job_id) is None:
        with closing(readonly(rt.db_path)) as db:
            row = get_job(db, job_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Vaga não encontrada.")
        rt.accounts.record_view(user["id"], dict(row))
    rt.accounts.set_applied(user["id"], job_id, payload.applied)
    visit = rt.accounts.visit(user["id"], job_id)
    return {"ok": True, "applied_at": visit["applied_at"] if visit else None}


@router.post("/api/v1/jobs/{job_id}/comments", status_code=201)
def create_comment(job_id: int, payload: CommentCreateRequest, request: Request):
    rt = _rt(request)
    _, user = _require_user(rt, request, check_csrf=True)
    with closing(readonly(rt.db_path)) as db:
        row = db.execute("SELECT id,title,company FROM postings WHERE id=?", (job_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Vaga não encontrada.")
    try:
        cid = rt.accounts.add_comment(user["id"], dict(row), payload.body)
    except acc.AccountError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return {"ok": True, "id": cid}


@router.delete("/api/v1/comments/{comment_id}")
def remove_comment(comment_id: int, request: Request):
    rt = _rt(request)
    _, user = _require_user(rt, request, check_csrf=True)
    return {"ok": rt.accounts.delete_comment(user["id"], comment_id)}


@router.post("/api/v1/comments/{comment_id}/report")
def report_comment(comment_id: int, payload: CommentReportRequest, request: Request):
    rt = _rt(request)
    _, user = _require_user(rt, request, check_csrf=True)
    if not rt.accounts.report_hour.allow(user["id"]):
        raise HTTPException(status_code=429, detail="Muitas denúncias em pouco tempo. Tente mais tarde.")
    return {"ok": rt.accounts.report_comment(user["id"], comment_id, payload.reason)}
