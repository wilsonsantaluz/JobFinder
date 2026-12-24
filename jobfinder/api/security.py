"""Utilitários de segurança HTTP: IP real, Same-Origin, CSRF, cookies e cabeçalhos CSP."""
from urllib.parse import urlsplit

from fastapi import HTTPException, Request, Response

from jobfinder import accounts as acc

COOKIE = "jf_session"
PUBLIC_URL = "https://jobfinder.wrluz.com"
PROJECT_URL = "https://github.com/wilsonsantaluz/JobFinder"

API_CSP = "default-src 'none'; frame-ancestors 'none'"


def build_html_csp(turnstile_enabled: bool = False) -> str:
    if turnstile_enabled:
        return (
            "default-src 'self'; "
            "script-src 'self' https://challenges.cloudflare.com; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; "
            "font-src 'self' data:; "
            "connect-src 'self' https://challenges.cloudflare.com; "
            "frame-src https://challenges.cloudflare.com; "
            "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
        )
    return (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "font-src 'self' data:; "
        "connect-src 'self'; "
        "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
    )


def client_ip(request: Request, trust_proxy: bool) -> str:
    if trust_proxy:
        cf_ip = request.headers.get("cf-connecting-ip")
        if cf_ip:
            return cf_ip.strip()
        xff = request.headers.get("x-forwarded-for")
        if xff:
            return xff.split(",")[0].strip()
    return request.client.host if request.client else "127.0.0.1"


def _origin_key(url) -> tuple[str, str, int]:
    scheme = url.scheme.lower()
    return (scheme, (url.hostname or "").lower(), url.port or (443 if scheme == "https" else 80))


def same_origin(request: Request, trust_proxy: bool, public_url: str) -> bool:
    if request.headers.get("sec-fetch-site") == "cross-site":
        return False
    origin = request.headers.get("origin")
    if origin is None:
        return True
    expected = public_url if trust_proxy else "http://" + (request.headers.get("host") or "")
    try:
        actual, allowed = urlsplit(origin), urlsplit(expected)
        return (
            actual.scheme in ("http", "https")
            and bool(actual.hostname)
            and not (actual.username or actual.password or actual.path or actual.query or actual.fragment)
            and _origin_key(actual) == _origin_key(allowed)
        )
    except ValueError:
        return False


def safe_next(value: str | None) -> str:
    value = value or ""
    if value.startswith("/") and not value.startswith("//") and "\\" not in value and len(value) < 200 and value.isprintable():
        return value
    return "/"


def link_ok(url: str | None) -> bool:
    p = urlsplit(str(url or ""))
    return p.scheme == "https" and bool(p.hostname) and not p.username


def set_session_cookie(response: Response, token: str, secure_cookies: bool) -> None:
    response.set_cookie(
        key=COOKIE,
        value=token,
        max_age=acc.SESSION_DAYS * 86400,
        path="/",
        httponly=True,
        secure=secure_cookies,
        samesite="lax",
    )


def clear_session_cookie(response: Response, secure_cookies: bool) -> None:
    response.delete_cookie(
        key=COOKIE,
        path="/",
        httponly=True,
        secure=secure_cookies,
        samesite="lax",
    )


def apply_security_headers(
    response: Response,
    *,
    is_html: bool = False,
    private: bool = False,
    turnstile_enabled: bool = False,
) -> None:
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("Vary", "Cookie")
    if is_html:
        response.headers.setdefault("Content-Security-Policy", build_html_csp(turnstile_enabled))
    else:
        response.headers.setdefault("Content-Security-Policy", API_CSP)
    if private:
        response.headers["Cache-Control"] = "no-store"
        response.headers["CDN-Cache-Control"] = "no-store"
        response.headers["Cloudflare-CDN-Cache-Control"] = "no-store"
    else:
        response.headers.setdefault("Cache-Control", "public, max-age=60")


def require_csrf(
    request: Request,
    accounts,
    session_token: str,
    trust_proxy: bool,
    public_url: str,
) -> None:
    if not same_origin(request, trust_proxy, public_url):
        raise HTTPException(status_code=403, detail="Origem da requisição não permitida.")
    csrf_value = request.headers.get("x-csrf-token", "")
    if not accounts.csrf_valid(csrf_value, session_token or None):
        raise HTTPException(status_code=403, detail="Sua sessão ou formulário expirou. Recarregue e tente novamente.")
