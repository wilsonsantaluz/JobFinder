"""CLI do painel interno somente leitura (FastAPI + Uvicorn + React/MUI)."""
import argparse

import uvicorn

from jobfinder.api.dashboard import create_dashboard_app


def main(argv=None):
    p = argparse.ArgumentParser(prog="jobfinder dashboard", description="Read-only JobFinder dashboard. Bind to loopback; use SSH tunnel for remote access.")
    p.add_argument("--db", default="jobfinder.sqlite3")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=18765)
    a = p.parse_args(argv)
    # Recusa intencionalmente bind público sem proxy reverso autenticado.
    if a.host not in ("127.0.0.1", "localhost"):
        p.error("Somente loopback IPv4; utilize túnel SSH ou proxy autenticado")
    app = create_dashboard_app(a.db)
    print(f"JobFinder dashboard: http://127.0.0.1:{a.port}", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=a.port, timeout_keep_alive=15, access_log=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
