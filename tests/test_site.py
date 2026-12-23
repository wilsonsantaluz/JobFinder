import json
import sqlite3
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import ats
import publicsite as jfsite
from tests.test_ats import make_db, board, Fake, GH, gh

def seed(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript("CREATE TABLE companies(domain TEXT PRIMARY KEY,name TEXT,homepage TEXT,sector TEXT,discovered_at TEXT,last_checked TEXT,state TEXT);"
                     "CREATE TABLE career_sources(domain TEXT,url TEXT,adapter TEXT,board TEXT,evidence_url TEXT,first_seen TEXT,last_seen TEXT,state TEXT);")
    ats.ensure_schema(db)
    ats.add_board(db, "greenhouse", "acme", "Acme <b>Ltda</b>", "acme.com")
    row = db.execute("SELECT * FROM ats_boards").fetchone()
    now = time.time()
    jobs = (gh((1, "Engenheiro de Dados Sênior", "São Paulo, SP"), (2, "Software Engineer <script>alert(1)</script>", "Remote - Brazil"),
               (3, "AI Architect", "Remote - EU"), (4, "Vendedor", "SP")))
    ats.scan_board(db, Fake({GH: jobs}), row, clock=lambda: now - 100000)           # baseline
    row = db.execute("SELECT * FROM ats_boards").fetchone()
    ats.scan_board(db, Fake({GH: jobs.replace("]}", ',{"id":5,"title":"Mobile Developer Jr","absolute_url":"https://job-boards.greenhouse.io/acme/jobs/5","location":{"name":"Recife"}}]}')}),
                   row, clock=lambda: now - 60)                                      # vaga nova depois do baseline
    db.commit()
    db.close()

class SiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.path = str(Path(cls.tmp.name) / "t.sqlite3")
        seed(cls.path)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), jfsite.handler(cls.path, per_minute=1000))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.tmp.cleanup()

    def get(self, path):
        with urlopen(self.base + path, timeout=5) as r:
            return r.status, r.headers, r.read().decode()

    def test_home_lists_only_tech_and_escapes_html(self):
        status, headers, body = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn("Engenheiro de Dados", body)
        self.assertNotIn("Vendedor", body)
        self.assertNotIn("<script>alert", body)
        self.assertIn("&lt;script&gt;", body)
        self.assertIn("Acme &lt;b&gt;Ltda", body)
        self.assertIn("default-src 'none'", headers["Content-Security-Policy"])

    def test_accent_insensitive_search_and_filters(self):
        self.assertIn("Engenheiro de Dados", self.get("/?q=senior+dados")[2])
        self.assertNotIn("AI Architect", self.get("/?q=senior")[2])
        self.assertIn("1 resultado<", self.get("/?familia=ai_ml")[2])
        self.assertIn("Mobile Developer", self.get("/?nivel=junior")[2])
        self.assertIn("1 resultado<", self.get("/?pais=global")[2])           # AI Architect, remoto sem país
        self.assertIn("AI Architect", self.get("/?pais=global")[2])
        self.assertNotIn("AI Architect", self.get("/?pais=br")[2])
        self.assertIn("0 resultados", self.get("/?q=cobol")[2])

    def test_new_badge_only_for_post_baseline(self):
        body = self.get("/")[2]
        self.assertEqual(body.count("badge-new"), 1)
        self.assertIn("Mobile Developer Jr</a><span class=\"badge-new\">", body)

    def test_json_feed_detail_and_404(self):
        data = json.loads(self.get("/api/vagas?q=architect")[2])
        self.assertEqual(data["total"], 1)
        job_id = data["items"][0]["id"]
        status, _, body = self.get(f"/vaga/{job_id}")
        self.assertIn("Ver vaga no site da empresa", body)
        self.assertIn("rel=\"nofollow noopener noreferrer\"", body)
        self.assertIn("<feed", self.get("/feed.xml")[2])
        for bad in ("/vaga/99999", "/vaga/abc", "/nada", "/vaga/1;drop"):
            with self.assertRaises(HTTPError) as cm:
                self.get(bad)
            self.assertEqual(cm.exception.code, 404)

    def test_methods_and_sql_injection_attempts(self):
        with self.assertRaises(HTTPError) as cm:
            urlopen(Request(self.base + "/", data=b"x", method="POST"), timeout=5)
        self.assertEqual(cm.exception.code, 405)
        self.assertEqual(self.get("/?q=%27%3B+DROP+TABLE+postings%3B--")[0], 200)
        self.assertEqual(self.get("/?familia=%27+OR+1%3D1&page=-5&q=%25")[0], 200)
        self.assertIn("Engenheiro de Dados", self.get("/")[2])

    def test_health_and_companies(self):
        self.assertEqual(json.loads(self.get("/health")[2]), {"status": "ok"})
        self.assertIn("vagas", self.get("/empresas")[2])

    def test_stale_postings_hidden(self):
        db = sqlite3.connect(self.path)
        db.execute("UPDATE postings SET last_seen=? WHERE ext_id='1'", (time.time() - ats.VISIBLE_WINDOW - 10,))
        db.commit(); db.close()
        jfsite.Cache  # cache por processo: nova instância sem cache
        srv = ThreadingHTTPServer(("127.0.0.1", 0), jfsite.handler(self.path, per_minute=1000))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with urlopen(f"http://127.0.0.1:{srv.server_port}/", timeout=5) as r:
                self.assertNotIn("Engenheiro de Dados", r.read().decode())
        finally:
            srv.shutdown(); srv.server_close()
            db = sqlite3.connect(self.path)
            db.execute("UPDATE postings SET last_seen=? WHERE ext_id='1'", (time.time() - 60,)); db.commit(); db.close()

class LimiterTests(unittest.TestCase):
    def test_rate_limit_per_ip(self):
        lim = jfsite.Limiter(3)
        self.assertEqual([lim.allow("a", 0), lim.allow("a", 1), lim.allow("a", 2), lim.allow("a", 3)], [True, True, True, False])
        self.assertTrue(lim.allow("b", 3))
        self.assertTrue(lim.allow("a", 62))

    def test_429_on_server(self):
        with tempfile.TemporaryDirectory() as d:
            p = str(Path(d) / "t.sqlite3"); seed(p)
            srv = ThreadingHTTPServer(("127.0.0.1", 0), jfsite.handler(p, per_minute=2))
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            try:
                codes = []
                for _ in range(4):
                    try:
                        codes.append(urlopen(f"http://127.0.0.1:{srv.server_port}/sobre", timeout=5).status)
                    except HTTPError as e:
                        codes.append(e.code)
                self.assertEqual(codes, [200, 200, 429, 429])
            finally:
                srv.shutdown(); srv.server_close()

    def test_ago(self):
        self.assertEqual(jfsite.ago(1000, 1000 + 7200), "há 2 h")
        self.assertEqual(jfsite.ago(1000, 1000 + 86400 * 3), "há 3 dias")

if __name__ == "__main__":
    unittest.main()
