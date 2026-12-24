"""Rotas de autenticação opcional (sessão por cookie HttpOnly + CSRF)."""
from fastapi import APIRouter, HTTPException, Request, Response

from jobfinder import accounts as acc
from jobfinder.api.schemas import (
    AuthResultResponse,
    AuthStateResponse,
    LoginRequest,
    RecoverRequest,
    RegisterRequest,
)
from jobfinder.api.security import (
    COOKIE,
    clear_session_cookie,
    client_ip,
    require_csrf,
    set_session_cookie,
)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _rt(request: Request):
    return request.app.state.runtime


def _session_user(rt, request: Request):
    if not rt.accounts:
        return "", None
    token = request.cookies.get(COOKIE, "")
    user = rt.accounts.user_for(token) if token else None
    return (token if user else ""), user


def _public_user(user: dict, rt=None) -> dict:
    return {
        "is_owner": bool(rt and user["email"].lower() in rt.owners),
        "id": user["id"],
        "email": user["email"],
        "nickname": user.get("nickname") or "",
        "banned": bool(user.get("banned")),
    }


def _require_accounts(rt):
    if not rt.accounts:
        raise HTTPException(status_code=404, detail="Contas desativadas nesta instância.")


@router.get("/me", response_model=AuthStateResponse)
def auth_me(request: Request):
    rt = _rt(request)
    token, user = _session_user(rt, request)
    csrf = ""
    if rt.accounts:
        csrf = rt.accounts.csrf_for_session(token) if user else rt.accounts.csrf_anonymous()
    return {
        "accounts_enabled": rt.accounts is not None,
        "user": _public_user(user, rt) if user else None,
        "csrf_token": csrf,
        "turnstile_sitekey": rt.turnstile["sitekey"] if rt.turnstile else "",
        "min_password": acc.MIN_PASSWORD,
        "max_password": acc.MAX_PASSWORD,
        "comment_min": acc.COMMENT_MIN,
        "comment_max": acc.COMMENT_MAX,
    }


@router.post("/register", response_model=AuthResultResponse)
def register(payload: RegisterRequest, request: Request, response: Response):
    rt = _rt(request)
    _require_accounts(rt)
    token, current = _session_user(rt, request)
    if current:
        raise HTTPException(status_code=400, detail="Você já está conectado.")
    require_csrf(request, rt.accounts, token, rt.trust_proxy, rt.public_url)
    ip = client_ip(request, rt.trust_proxy)
    if not rt.accounts.register_ip.allow(ip):
        raise HTTPException(status_code=429, detail="Muitos cadastros deste endereço. Tente mais tarde.")
    if rt.turnstile and not rt.verify(rt.turnstile["secret"], payload.turnstile_token, ip):
        raise HTTPException(status_code=400, detail="Não conseguimos confirmar que você é uma pessoa. Tente de novo.")
    if not payload.accepted_terms:
        raise HTTPException(status_code=400, detail="É preciso aceitar a política de privacidade.")
    email = payload.email.strip().lower()[:254]
    nick = " ".join(payload.nickname.split())[:40]
    if not nick:
        raise HTTPException(status_code=400, detail="Escolha um apelido público.")
    try:
        user_id, code = rt.accounts.register(email, payload.password, nick)
    except acc.AccountError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    new_token = rt.accounts.create_session(user_id)
    set_session_cookie(response, new_token, rt.secure_cookies)
    return {
        "user": _public_user({"id": user_id, "email": email, "nickname": nick, "banned": False}, rt),
        "csrf_token": rt.accounts.csrf_for_session(new_token),
        "recovery_code": code,
    }


@router.post("/login", response_model=AuthResultResponse)
def login(payload: LoginRequest, request: Request, response: Response):
    rt = _rt(request)
    _require_accounts(rt)
    token, current = _session_user(rt, request)
    if current:
        return {"user": _public_user(current, rt), "csrf_token": rt.accounts.csrf_for_session(token)}
    require_csrf(request, rt.accounts, token, rt.trust_proxy, rt.public_url)
    ip = client_ip(request, rt.trust_proxy)
    email = payload.email.strip().lower()[:254]
    if not (rt.accounts.login_ip.check(ip) and rt.accounts.login_email.check(email)):
        raise HTTPException(status_code=429, detail="Muitas tentativas. Aguarde alguns minutos e tente de novo.")
    user_id = rt.accounts.authenticate(email, payload.password)
    if user_id is None:
        rt.accounts.login_ip.hit(ip)
        rt.accounts.login_email.hit(email)
        raise HTTPException(status_code=401, detail="E-mail ou senha incorretos.")
    new_token = rt.accounts.create_session(user_id)
    user = rt.accounts.user_for(new_token)
    set_session_cookie(response, new_token, rt.secure_cookies)
    return {"user": _public_user(user, rt), "csrf_token": rt.accounts.csrf_for_session(new_token)}


@router.post("/recover", response_model=AuthResultResponse)
def recover(payload: RecoverRequest, request: Request, response: Response):
    rt = _rt(request)
    _require_accounts(rt)
    token, _ = _session_user(rt, request)
    require_csrf(request, rt.accounts, token, rt.trust_proxy, rt.public_url)
    ip = client_ip(request, rt.trust_proxy)
    email = payload.email.strip().lower()[:254]
    if not (rt.accounts.recover_ip.check(ip) and rt.accounts.recover_email.check(email)):
        raise HTTPException(status_code=429, detail="Muitas tentativas. Tente mais tarde.")
    try:
        result = rt.accounts.recover(email, payload.code, payload.password)
    except acc.AccountError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    if result is None:
        rt.accounts.recover_ip.hit(ip)
        rt.accounts.recover_email.hit(email)
        raise HTTPException(status_code=400, detail="E-mail ou código de recuperação incorretos.")
    user_id, new_code = result
    new_token = rt.accounts.create_session(user_id)
    user = rt.accounts.user_for(new_token)
    set_session_cookie(response, new_token, rt.secure_cookies)
    return {
        "user": _public_user(user, rt),
        "csrf_token": rt.accounts.csrf_for_session(new_token),
        "recovery_code": new_code,
    }


@router.post("/logout")
def logout(request: Request, response: Response):
    rt = _rt(request)
    _require_accounts(rt)
    token, user = _session_user(rt, request)
    require_csrf(request, rt.accounts, token, rt.trust_proxy, rt.public_url)
    if user:
        rt.accounts.end_session(token)
    clear_session_cookie(response, rt.secure_cookies)
    return {"ok": True, "csrf_token": rt.accounts.csrf_anonymous()}
