"""CLI do site público (FastAPI + Uvicorn + SPA React/MUI)."""
import argparse

import uvicorn

from jobfinder.api.public import PUBLIC_URL, create_public_app
from jobfinder.accounts.profile import load_owner_emails
from jobfinder.infra.turnstile import load_turnstile


def main(argv=None):
    p = argparse.ArgumentParser(prog="jobfinder site", description="Site público de busca de vagas (FastAPI + React/MUI).")
    p.add_argument("--db", default="jobfinder.sqlite3")
    p.add_argument("--users-db", default="", help="banco de contas; vazio desliga cadastro e login")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=18770)
    p.add_argument("--trust-proxy", action="store_true", help="usar CF-Connecting-IP para limites por IP")
    p.add_argument("--insecure-cookies", action="store_true", help="cookie sem Secure (apenas desenvolvimento em http)")
    p.add_argument("--turnstile-file", default="", help="JSON {sitekey, secret} do Cloudflare Turnstile; ausente = desligado")
    p.add_argument("--smtp-file", default="", help=argparse.SUPPRESS)  # compatibilidade: formulário público removido
    p.add_argument("--owner-file", default="", help='JSON {"emails": [...]}: contas que podem usar recursos restritos (perfil mestre)')
    p.add_argument("--public-url", default=PUBLIC_URL)
    p.add_argument("--rate", type=int, default=120, help="requisições por minuto por IP")
    a = p.parse_args(argv)
    app = create_public_app(
        a.db,
        trust_proxy=a.trust_proxy,
        per_minute=a.rate,
        users_db=a.users_db or None,
        secure_cookies=not a.insecure_cookies,
        turnstile=load_turnstile(a.turnstile_file) if a.turnstile_file else None,
        public_url=a.public_url.rstrip("/"),
        owners=load_owner_emails(a.owner_file) if a.owner_file else frozenset(),
    )
    print(f"JobFinder site: http://{a.host}:{a.port} (contas {'ligadas' if a.users_db else 'desligadas'})", flush=True)
    uvicorn.run(app, host=a.host, port=a.port, timeout_keep_alive=15, limit_concurrency=48, access_log=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
