"""CLI do painel interno somente leitura."""
import argparse
from http.server import ThreadingHTTPServer

from jobfinder.web.dashboard import handler


def main(argv=None):
    p = argparse.ArgumentParser(prog="jobfinder dashboard", description="Read-only JobFinder dashboard. Bind to loopback; use SSH tunnel for remote access.")
    p.add_argument("--db", default="jobfinder.sqlite3")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=18765)
    a = p.parse_args(argv)
    # Deliberately refuse a public binding without an authenticated reverse proxy.
    if a.host != "127.0.0.1" and a.host != "localhost":
        p.error("Somente loopback IPv4; utilize túnel SSH ou proxy autenticado")
    server = ThreadingHTTPServer(("127.0.0.1", a.port), handler(a.db))
    try:
        print(f"JobFinder: http://127.0.0.1:{a.port}")
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
