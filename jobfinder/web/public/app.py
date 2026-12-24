"""Roteamento e handler HTTP do site público de busca de vagas."""
import json
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

from jobfinder import accounts as acc
from jobfinder.domain.text import esc
from jobfinder.infra.db import readonly
from jobfinder.infra.rate_limit import Cache, Limiter
from jobfinder.web.public.actions import route_post
from jobfinder.web.public.pages import (
    ABOUT,
    PRIVACY,
    PUBLIC_URL,
    api_jobs,
    feed,
    page_account,
    page_companies,
    page_home,
    page_job,
    page_login,
    page_recover,
    page_register,
    page_static,
    robots,
    sitemap,
)
from jobfinder.web.public.turnstile import turnstile_verify
from jobfinder.web.public.ui import BRAND, CSS, Ctx, PROJECT_URL, shell
from jobfinder.web.server import IDLE_TIMEOUT, arg, link_ok, redirect, resp, safe_next

COOKIE = "jf_session"
CACHEABLE = ("/", "/empresas", "/sobre", "/privacidade", "/api/vagas", "/feed.xml", "/robots.txt", "/sitemap.xml")
POST_STATIC = ("/cadastro", "/entrar", "/recuperar", "/sair", "/conta/excluir", "/conta/apelido")
DEFAULT_CSP = "default-src 'none'; img-src 'self'; style-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"


@dataclass(slots=True)
class SiteRuntime:
    """Dependências injetadas no handler HTTP do site público (DIP)."""

    db_path: str
    trust_proxy: bool
    accounts: Any
    secure_cookies: bool
    turnstile: dict[str, str] | None
    verify: Any
    public_url: str
    limiter: Limiter
    cache: Cache


def _is_allowed_post(path):
    return (
        path in POST_STATIC
        or (path.startswith("/vaga/") and path.endswith(("/candidatura", "/comentar")))
        or (path.startswith("/comentario/") and path.endswith(("/excluir", "/denunciar")))
    )


def _route_job_get(db, path, now, ctx):
    tail = path[6:]
    if not (tail.isdigit() and len(tail) < 12):
        return 404, "text/plain; charset=utf-8", "Not found"
    visit = None
    if ctx.on and ctx.user:
        row = db.execute("SELECT id,title,company,location,url FROM postings WHERE id=?", (int(tail),)).fetchone()
        if row:
            ctx.accounts.record_view(ctx.user["id"], dict(row))
            visit = ctx.accounts.visit(ctx.user["id"], int(tail))
    return page_job(db, int(tail), now, ctx, visit)


def _route_account_get(db, path, query, now, ctx):
    nxt = safe_next(arg(query, "next"))
    if path in ("/cadastro", "/entrar", "/recuperar") and ctx.user:
        return redirect("/conta")
    if path == "/cadastro":
        return page_register(ctx, nxt=nxt)
    if path == "/entrar":
        return page_login(ctx, nxt=nxt)
    if path == "/recuperar":
        return page_recover(ctx)
    if path in ("/conta", "/conta/exportar"):
        if not ctx.user:
            return redirect("/entrar?" + urlencode({"next": path}))
        if path == "/conta":
            return page_account(db, ctx, query, now)
        data = json.dumps(ctx.accounts.export(ctx.user["id"]), ensure_ascii=False, indent=1)
        return resp(200, "application/json; charset=utf-8", data, {"Content-Disposition": 'attachment; filename="meus-dados-jobfinder.json"'})
    return 404, "text/plain; charset=utf-8", "Not found"


def route_get(db, path, query, now, ctx, public_url=PUBLIC_URL):
    if path == "/robots.txt":
        return robots(public_url)
    if path == "/sitemap.xml":
        return sitemap(db, now, public_url)
    if path == "/sobre-mim":
        return redirect(PROJECT_URL, 301)   # link antigo, sem página ou dados pessoais
    if path == "/":
        return page_home(db, query, now, ctx)
    if path.startswith("/vaga/"):
        return _route_job_get(db, path, now, ctx)
    if path.startswith("/ir/"):
        tail = path[4:]
        row = db.execute("SELECT id,title,company,location,url FROM postings WHERE id=?", (int(tail),)).fetchone() if tail.isdigit() and len(tail) < 12 else None
        if row is None or not link_ok(row["url"]):
            return 404, "text/plain; charset=utf-8", "Not found"
        if ctx.on and ctx.user:
            ctx.accounts.record_click(ctx.user["id"], dict(row))
        return redirect(row["url"], 302)
    if path == "/empresas":
        return page_companies(db, query, now, ctx)
    if path == "/sobre":
        return page_static("Como funciona — JobFinder", ABOUT, ctx)
    if path == "/privacidade":
        return page_static("Privacidade e termos — JobFinder", PRIVACY, ctx)
    if path == "/api/vagas":
        return api_jobs(db, query, now)
    if path == "/feed.xml":
        return feed(db, query, now)
    if ctx.on:
        return _route_account_get(db, path, query, now, ctx)
    return 404, "text/plain; charset=utf-8", "Not found"


def _origin_key(url):
    return (url.scheme.lower(), (url.hostname or "").lower(), url.port or (443 if url.scheme == "https" else 80))


class _PublicHandler(BaseHTTPRequestHandler):
    server_version = "JobFinder"
    timeout = IDLE_TIMEOUT
    rt: SiteRuntime

    def client_ip(self):
        if self.rt.trust_proxy:
            return (self.headers.get("CF-Connecting-IP") or self.headers.get("X-Forwarded-For", "").split(",")[0].strip()
                    or self.client_address[0])
        return self.client_address[0]

    def send(self, status, ctype, body, head=False, extra=None, csp=None):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        # no-referrer pode produzir Origin: null em POST de formulários do navegador.
        # same-origin preserva a origem nos POSTs internos e não divulga referer fora do site.
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Content-Security-Policy", csp or DEFAULT_CSP)
        self.send_header("Vary", "Cookie")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if not head:
            self.wfile.write(data)

    def token(self):
        raw = self.headers.get("Cookie", "")
        if COOKIE not in raw:
            return ""
        try:
            jar = SimpleCookie()
            jar.load(raw)
            return jar[COOKIE].value if COOKIE in jar else ""
        except Exception:
            return ""

    def context(self):
        rt = self.rt
        token = self.token()
        user = rt.accounts.user_for(token) if rt.accounts and token else None
        return Ctx(rt.accounts, token if user else "", user, rt.turnstile["sitekey"] if rt.turnstile else ""), bool(token)

    def cookie(self, token, clear=False):
        max_age = 0 if clear else acc.SESSION_DAYS * 86400
        base = f"{COOKIE}={'' if clear else token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={max_age}"
        return {"Set-Cookie": base + ("; Secure" if self.rt.secure_cookies else "")}

    def reply(self, result, head, private):
        status, ctype, body = result[:3]
        extra = dict(result[3]) if len(result) > 3 else {}
        csp = extra.pop("_csp", None)
        extra.setdefault("Cache-Control", "no-store" if private or status != 200 else "public, max-age=60")
        if private:
            extra.setdefault("CDN-Cache-Control", "no-store")
            extra.setdefault("Cloudflare-CDN-Cache-Control", "no-store")
        self.send(status, ctype, body, head, extra, csp)

    def _serve_static(self, path, head):
        if path == "/health":
            try:
                with closing(readonly(self.rt.db_path)) as db:
                    db.execute("SELECT 1 FROM postings LIMIT 1").fetchone()
                self.send(200, "application/json", b'{"status":"ok"}', head, {"Cache-Control": "no-store"})
            except sqlite3.Error:
                self.send(503, "application/json", b'{"status":"unavailable"}', head)
            return True
        if path == "/site.css":
            self.send(200, "text/css; charset=utf-8", CSS.read_bytes(), head, {"Cache-Control": "public, max-age=3600"})
            return True
        if path == "/brand.svg":
            self.send(200, "image/svg+xml", BRAND.read_bytes(), head, {"Cache-Control": "public, max-age=3600"})
            return True
        if path == "/wilson.jpg":
            self.reply(resp(410, "text/plain; charset=utf-8", "Imagem removida."), head, private=True)
            return True
        return False

    def serve(self, head):
        p = urlsplit(self.path)
        if self._serve_static(p.path, head):
            return
        if not self.rt.limiter.allow(self.client_ip()):
            return self.send(429, "text/plain; charset=utf-8", "Muitas requisições. Tente novamente em instantes.", head, {"Retry-After": "30"})
        ctx, has_cookie = self.context()
        key = p.path + "?" + p.query
        cacheable = p.path in CACHEABLE or p.path.startswith("/vaga/")
        use_cache = cacheable and not has_cookie
        cached = self.rt.cache.get(key) if use_cache else None
        if cached is None:
            try:
                with closing(readonly(self.rt.db_path)) as db:
                    cached = route_get(db, p.path, parse_qs(p.query, max_num_fields=20), time.time(), ctx, public_url=self.rt.public_url)
            except (sqlite3.Error, OSError, ValueError):
                return self.send(503, "text/plain; charset=utf-8", "Serviço temporariamente indisponível.", head, {"Retry-After": "60"})
            if use_cache and cached[0] == 200 and len(cached) == 3:
                self.rt.cache.put(key, cached)
        self.reply(cached, head, private=bool(ctx.user) or has_cookie or not cacheable)

    def do_GET(self):
        self.serve(False)

    def do_HEAD(self):
        self.serve(True)

    def read_form(self):
        try:
            length = min(int(self.headers.get("Content-Length") or 0), 8192)
        except ValueError:
            length = 0
        raw = self.rfile.read(length) if length > 0 else b""
        return {k: v[0] for k, v in parse_qs(raw.decode("utf-8", "replace"), keep_blank_values=True, max_num_fields=20).items()}

    def same_origin(self):
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            return False
        origin = self.headers.get("Origin")
        if origin is None:
            return True    # clientes antigos podem não enviar Origin; CSRF continua obrigatório
        # Atrás do Caddy/Cloudflare, Host pode ser o serviço interno e o transporte é HTTP.
        # Usar exclusivamente a origem pública configurada evita confiar em cabeçalhos
        # X-Forwarded-Host/Proto arbitrários e não enfraquece a proteção contra outros sites.
        expected = self.rt.public_url if self.rt.trust_proxy else "http://" + (self.headers.get("Host") or "")
        try:
            actual, allowed = urlsplit(origin), urlsplit(expected)
            return (actual.scheme in ("http", "https") and bool(actual.hostname)
                    and not (actual.username or actual.password or actual.path or actual.query or actual.fragment)
                    and _origin_key(actual) == _origin_key(allowed))
        except ValueError:
            return False

    def invalid_form(self, path, form, ctx, origin_ok):
        # Não refazer a ação rejeitada nem exibir valores enviados por outra origem.
        text = "Sua sessão ou formulário expirou. Preencha a senha novamente e tente continuar."
        if origin_ok and not ctx.user:
            email = (form.get("email") or "").strip()[:254]
            nxt = safe_next(form.get("next"))
            nick = (form.get("nickname") or "")[:24]
            if path == "/cadastro":
                return (403, *page_register(ctx, text, email, nxt, nick)[1:])
            if path == "/entrar":
                return page_login(ctx, text, email, nxt, 403)
            if path == "/recuperar":
                return (403, *page_recover(ctx, text, email)[1:])
        retry = path if path in ("/cadastro", "/entrar", "/recuperar", "/conta") else "/"
        body = ('<article class="prose narrow"><h1>Requisição inválida ou expirada</h1>'
                '<p>Nenhuma alteração foi realizada. Abra o formulário novamente e tente de novo.</p>'
                f'<p><a class="cta" href="{esc(retry)}">Voltar e tentar novamente</a></p></article>')
        return resp(403, "text/html; charset=utf-8", shell("Tente novamente — JobFinder", body, ctx))

    def do_POST(self):
        form = self.read_form()                      # sempre esvazia o corpo (evita reset da conexão)
        p = urlsplit(self.path)
        if self.rt.accounts is None or not _is_allowed_post(p.path):
            return self.send(405, "text/plain; charset=utf-8", "Método não permitido", extra={"Allow": "GET, HEAD"})
        if not self.rt.limiter.allow(self.client_ip()):
            return self.send(429, "text/plain; charset=utf-8", "Muitas requisições.", extra={"Retry-After": "30"})
        ctx, _ = self.context()
        origin_ok = self.same_origin()
        if not origin_ok or not self.rt.accounts.csrf_valid(form.get("csrf"), ctx.token or None):
            return self.reply(self.invalid_form(p.path, form, ctx, origin_ok), False, private=True)
        if ctx.user and p.path in ("/cadastro", "/entrar", "/recuperar"):
            return self.reply(redirect("/conta"), False, private=True)
        try:
            result = route_post(self.rt, p.path, form, ctx, self.client_ip(), self.cookie)
        except sqlite3.Error:
            return self.send(503, "text/plain; charset=utf-8", "Serviço temporariamente indisponível.", extra={"Retry-After": "60"})
        self.reply(result, False, private=True)

    def log_message(self, fmt, *args):
        pass


def handler(db_path, trust_proxy=False, per_minute=120, users_db=None, secure_cookies=True, register_per_hour=10,
            turnstile=None, verify=None, public_url=PUBLIC_URL):
    runtime = SiteRuntime(
        db_path=str(db_path),
        trust_proxy=trust_proxy,
        accounts=acc.Accounts(users_db, register_per_hour=register_per_hour) if users_db else None,
        secure_cookies=secure_cookies,
        turnstile=turnstile,
        verify=verify or turnstile_verify,
        public_url=public_url.rstrip("/"),
        limiter=Limiter(per_minute),
        cache=Cache(),
    )
    return type("PublicHandler", (_PublicHandler,), {"rt": runtime})
