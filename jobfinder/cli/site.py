"""CLI do site público de busca de vagas."""
import argparse

from jobfinder.web.public import BoundedServer, PUBLIC_URL, handler, load_turnstile


def main(argv=None):
    p = argparse.ArgumentParser(prog="jobfinder site", description="Site público de busca de vagas de tecnologia, com contas opcionais.")
    p.add_argument("--db", default="jobfinder.sqlite3")
    p.add_argument("--users-db", default="", help="banco de contas; vazio desliga cadastro e login")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=18770)
    p.add_argument("--trust-proxy", action="store_true", help="usar CF-Connecting-IP para limites por IP")
    p.add_argument("--insecure-cookies", action="store_true", help="cookie sem Secure (apenas desenvolvimento em http)")
    p.add_argument("--turnstile-file", default="", help="JSON {sitekey, secret} do Cloudflare Turnstile; ausente = desligado")
    p.add_argument("--smtp-file", default="", help=argparse.SUPPRESS)  # compatibilidade: formulário público removido
    p.add_argument("--public-url", default=PUBLIC_URL)
    p.add_argument("--rate", type=int, default=120, help="requisições por minuto por IP")
    a = p.parse_args(argv)
    server = BoundedServer(
        (a.host, a.port),
        handler(
            a.db,
            a.trust_proxy,
            a.rate,
            a.users_db or None,
            not a.insecure_cookies,
            turnstile=load_turnstile(a.turnstile_file) if a.turnstile_file else None,
            public_url=a.public_url.rstrip("/"),
        ),
    )
    print(f"JobFinder site: http://{a.host}:{a.port} (contas {'ligadas' if a.users_db else 'desligadas'})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
