"""Handler HTTP somente leitura do painel interno."""
import json
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit

from jobfinder.infra.db import readonly
from jobfinder.web.dashboard.queries import metrics
from jobfinder.web.dashboard.views import CSS, VIEWS, render

DASHBOARD_CSP = "default-src 'none'; style-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"


class _DashboardHandler(BaseHTTPRequestHandler):
    db_path: str

    def reply(self, status, body, ctype):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", DASHBOARD_CSP)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = urlsplit(self.path)
        if p.path == "/dashboard.css":
            self.reply(200, CSS.read_bytes(), "text/css; charset=utf-8")
            return
        if p.path not in VIEWS and p.path not in ("/health", "/api/metrics"):
            self.reply(404, b"Not found", "text/plain")
            return
        try:
            with closing(readonly(self.db_path)) as db:
                if p.path == "/health":
                    db.execute("SELECT 1 FROM companies LIMIT 1").fetchone()
                    body = b'{"status":"ok"}'
                    ctype = "application/json"
                elif p.path == "/api/metrics":
                    body = json.dumps(metrics(db), ensure_ascii=False).encode()
                    ctype = "application/json; charset=utf-8"
                else:
                    body = render(db, p.path, parse_qs(p.query, max_num_fields=20)).encode()
                    ctype = "text/html; charset=utf-8"
            self.reply(200, body, ctype)
        except (sqlite3.Error, OSError, ValueError):
            self.reply(503, b"Database unavailable or query invalid", "text/plain")


def handler(path):
    return type("DashboardHandler", (_DashboardHandler,), {"db_path": path})
