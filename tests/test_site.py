import itertools
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from jobfinder.api.public import PUBLIC_URL, create_public_app
from jobfinder.infra.rate_limit import Limiter
from jobfinder.infra.turnstile import load_turnstile
from jobfinder.ingestion import ats
from tests.test_ats import Fake, GH, gh


def seed(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript(
        "CREATE TABLE companies(domain TEXT PRIMARY KEY,name TEXT,homepage TEXT,sector TEXT,discovered_at TEXT,last_checked TEXT,state TEXT);"
        "CREATE TABLE career_sources(domain TEXT,url TEXT,adapter TEXT,board TEXT,evidence_url TEXT,first_seen TEXT,last_seen TEXT,state TEXT);"
    )
    ats.ensure_schema(db)
    ats.add_board(db, "greenhouse", "acme", "Acme <b>Ltda</b>", "acme.com")
    row = db.execute("SELECT * FROM ats_boards").fetchone()
    now = time.time()
    jobs = gh(
        (1, "Engenheiro de Dados Sênior", "São Paulo, SP"),
        (2, "Software Engineer <script>alert(1)</script>", "Remote - Brazil"),
        (3, "AI Architect", "Remote - EU"),
        (4, "Vendedor", "SP"),
    )
    ats.scan_board(db, Fake({GH: jobs}), row, clock=lambda: now - 100000)
    row = db.execute("SELECT * FROM ats_boards").fetchone()
    ats.scan_board(
        db,
        Fake({GH: jobs.replace("]}", ',{"id":5,"title":"Mobile Developer Jr","absolute_url":"https://job-boards.greenhouse.io/acme/jobs/5","location":{"name":"Recife"}}]}')}),
        row,
        clock=lambda: now - 60,
    )
    db.commit()
    db.close()


class ApiClientHelper:
    """Wrapper fino sobre TestClient que gerencia X-CSRF-Token automaticamente."""

    def __init__(self, app, base_url="http://testserver"):
        self.client = TestClient(app, base_url=base_url)
        self.csrf = ""

    def sync_csrf(self, headers=None):
        res = self.client.get("/api/v1/auth/me", headers=headers)
        data = res.json()
        self.csrf = data.get("csrf_token", "")
        return data

    def post(self, path, json=None, headers=None, csrf=None):
        h = dict(headers or {})
        token = self.csrf if csrf is None else csrf
        if token:
            h["X-CSRF-Token"] = token
        return self.client.post(path, json=json, headers=h)

    def patch(self, path, json=None, headers=None, csrf=None):
        h = dict(headers or {})
        token = self.csrf if csrf is None else csrf
        if token:
            h["X-CSRF-Token"] = token
        return self.client.patch(path, json=json, headers=h)

    def delete(self, path, json=None, headers=None, csrf=None):
        h = dict(headers or {})
        token = self.csrf if csrf is None else csrf
        if token:
            h["X-CSRF-Token"] = token
        return self.client.request("DELETE", path, json=json, headers=h)


NICKS = (f"Usuario{i}" for i in itertools.count(1))


class SiteApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "t.sqlite3")
        seed(self.path)
        self.client = TestClient(create_public_app(self.path, per_minute=1000))

    def tearDown(self):
        self.tmp.cleanup()

    def test_exterior_filter_counts_everything_outside_brazil_except_remote_without_country(self):
        exterior = lambda: self.client.get("/api/v1/jobs", params={"pais": "exterior"}).json()["total"]
        self.assertEqual(exterior(), 0)                                             # fixture: 3 BR + 1 remoto sem país
        self.assertEqual(self.client.get("/api/v1/facets").json()["pais"]["exterior"], 0)
        db = sqlite3.connect(self.path)
        db.execute("UPDATE postings SET remote='onsite', country='' WHERE title='AI Architect'")       # ex.: "Berlin, Germany" sem país detectado
        db.commit()
        self.assertEqual(exterior(), 1)
        db.execute("UPDATE postings SET country='DE' WHERE title='AI Architect'")                      # com país conhecido
        db.commit()
        db.close()
        self.assertEqual(exterior(), 1)
        self.assertEqual(self.client.get("/api/v1/facets").json()["pais"]["exterior"], 1)
        self.assertEqual(self.client.get("/api/v1/jobs", params={"pais": "br"}).json()["total"], 3)   # BR não é afetado

    def test_jobs_list_filters_and_new_badge(self):
        data = self.client.get("/api/v1/jobs").json()
        self.assertEqual(data["total"], 4)
        titles = {j["title"] for j in data["items"]}
        self.assertNotIn("Vendedor", titles)
        new_items = [j for j in data["items"] if j["is_new"]]
        self.assertEqual(len(new_items), 1)
        self.assertEqual(new_items[0]["title"], "Mobile Developer Jr")

        # busca sem acento
        self.assertEqual(self.client.get("/api/v1/jobs", params={"q": "senior dados"}).json()["total"], 1)
        self.assertEqual(self.client.get("/api/v1/jobs", params={"q": "sao paulo"}).json()["total"], 1)
        self.assertEqual(self.client.get("/api/v1/jobs", params={"familia": "ai_ml"}).json()["total"], 1)
        self.assertEqual(self.client.get("/api/v1/jobs", params={"pais": "br"}).json()["total"], 3)
        self.assertEqual(self.client.get("/api/v1/jobs", params={"uf": "SP"}).json()["total"], 1)
        self.assertEqual(self.client.get("/api/v1/jobs", params={"uf": "PE", "cidade": "recife"}).json()["total"], 1)
        self.assertEqual(self.client.get("/api/v1/jobs", params={"q": "' OR 1=1--"}).json()["total"], 0)
        # alias legado
        self.assertEqual(self.client.get("/api/vagas").json()["total"], 4)

    def test_facets_companies_feed_health_and_redirect(self):
        fc = self.client.get("/api/v1/facets", params={"uf": "PE"}).json()
        self.assertEqual(fc["total"], 4)
        self.assertEqual(fc["cidades"][0]["key"], "recife")
        self.assertEqual(self.client.get("/api/v1/companies").json()[0]["count"], 4)
        self.assertEqual(self.client.get("/health").json()["status"], "ok")
        feed = self.client.get("/feed.xml")
        self.assertEqual(feed.status_code, 200)
        self.assertIn("application/atom+xml", feed.headers.get("Content-Type", ""))
        self.assertNotIn("<script>alert(1)</script>", feed.text)
        jid = self.client.get("/api/v1/jobs").json()["items"][0]["id"]
        redir = self.client.get(f"/ir/{jid}", follow_redirects=False)
        self.assertEqual(redir.status_code, 302)
        self.assertTrue(redir.headers["Location"].startswith("https://"))
        self.assertEqual(self.client.get("/api/v1/jobs/999999").status_code, 404)

    def test_stale_postings_hidden(self):
        db = sqlite3.connect(self.path)
        db.execute("UPDATE postings SET last_seen=?", (time.time() - 5 * 86400,))
        db.commit()
        db.close()
        self.assertEqual(self.client.get("/api/v1/jobs").json()["total"], 0)

    def test_rate_limit_429(self):
        limited = TestClient(create_public_app(self.path, per_minute=2))
        self.assertEqual(limited.get("/api/v1/jobs").status_code, 200)
        self.assertEqual(limited.get("/api/v1/jobs").status_code, 200)
        res = limited.get("/api/v1/jobs")
        self.assertEqual(res.status_code, 429)
        self.assertEqual(res.headers.get("Retry-After"), "30")

    def test_limiter_unit(self):
        lim = Limiter(2)
        self.assertTrue(lim.allow("1.1.1.1", 0))
        self.assertTrue(lim.allow("1.1.1.1", 10))
        self.assertFalse(lim.allow("1.1.1.1", 20))
        self.assertTrue(lim.allow("1.1.1.1", 61))


class AccountFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "t.sqlite3")
        seed(self.path)
        self.app = create_public_app(
            self.path,
            per_minute=1000,
            users_db=str(Path(self.tmp.name) / "u.sqlite3"),
            secure_cookies=False,
        )

    def tearDown(self):
        self.tmp.cleanup()

    def signup(self, email, password="senha-bem-longa-1", nickname=None):
        api = ApiClientHelper(self.app)
        api.sync_csrf()
        res = api.post(
            "/api/v1/auth/register",
            json={"email": email, "password": password, "nickname": nickname or next(NICKS), "accepted_terms": True},
        )
        if res.status_code == 200:
            api.csrf = res.json()["csrf_token"]
        return api, res

    def test_accounts_disabled_returns_404(self):
        client = TestClient(create_public_app(self.path, per_minute=1000))
        self.assertFalse(client.get("/api/v1/auth/me").json()["accounts_enabled"])
        self.assertEqual(client.get("/api/v1/account/history").status_code, 404)

    def test_register_login_recover_and_logout(self):
        api, res = self.signup("ana@example.com", "m9a2Kx")
        self.assertEqual(res.status_code, 200)
        code = res.json()["recovery_code"]
        self.assertIn("HttpOnly", res.headers.get("Set-Cookie", ""))
        self.assertEqual(res.headers.get("Cache-Control"), "no-store")
        self.assertEqual(res.headers.get("Cloudflare-CDN-Cache-Control"), "no-store")

        # logout
        out = api.post("/api/v1/auth/logout")
        self.assertEqual(out.status_code, 200)
        self.assertIsNone(api.sync_csrf()["user"])

        # login com senha errada e certa
        self.assertEqual(api.post("/api/v1/auth/login", json={"email": "ana@example.com", "password": "errada"}).status_code, 401)
        ok = api.post("/api/v1/auth/login", json={"email": "ana@example.com", "password": "m9a2Kx"})
        self.assertEqual(ok.status_code, 200)
        api.csrf = ok.json()["csrf_token"]

        # recuperação com novo código
        anon = ApiClientHelper(self.app)
        anon.sync_csrf()
        rec = anon.post("/api/v1/auth/recover", json={"email": "ana@example.com", "code": code, "password": "a3n8Bq"})
        self.assertEqual(rec.status_code, 200)
        self.assertNotEqual(rec.json()["recovery_code"], code)
        self.assertIsNone(api.sync_csrf()["user"])

    def test_csrf_and_proxy_origin_enforced(self):
        api = ApiClientHelper(self.app)
        api.sync_csrf()
        self.assertEqual(
            api.post("/api/v1/auth/register", json={"email": "x@x.com", "password": "m9a2Kx", "nickname": "TesteX", "accepted_terms": True}, csrf="invalid").status_code,
            403,
        )
        proxied = create_public_app(self.path, trust_proxy=True, per_minute=1000, users_db=str(Path(self.tmp.name) / "p.sqlite3"), secure_cookies=False)
        p = ApiClientHelper(proxied)
        public = {"Host": "site:18770", "Origin": PUBLIC_URL, "Sec-Fetch-Site": "same-origin"}
        p.sync_csrf(headers=public)
        payload = {"email": "proxy@example.com", "password": "k3R6ta", "nickname": "ProxyTest", "accepted_terms": True}
        for bad_origin in ("https://evil.example", "http://jobfinder.wrluz.com", "https://jobfinder.wrluz.com:8443", "null"):
            st = p.post("/api/v1/auth/register", json=payload, headers={**public, "Origin": bad_origin, "X-Forwarded-Host": "evil.example"}).status_code
            self.assertEqual(st, 403)
        self.assertEqual(p.post("/api/v1/auth/register", json=payload, headers=public).status_code, 200)

    def test_history_applied_comments_export_and_delete(self):
        api, res = self.signup("hist@example.com", nickname="MariaDev")
        self.assertEqual(res.status_code, 200)
        jid = api.client.get("/api/v1/jobs").json()["items"][0]["id"]
        self.assertEqual(api.client.get(f"/api/v1/jobs/{jid}").status_code, 200)
        self.assertEqual(api.post(f"/api/v1/jobs/{jid}/applied", json={"applied": True}).status_code, 200)

        hist = api.client.get("/api/v1/account/history", params={"aba": "candidaturas"}).json()
        self.assertEqual(hist["total"], 1)
        self.assertEqual(hist["counts"]["applied"], 1)

        # comentários: rejeita link, aceita texto limpo
        self.assertEqual(api.post(f"/api/v1/jobs/{jid}/comments", json={"body": "Veja https://evil.com"}).status_code, 400)
        c = api.post(f"/api/v1/jobs/{jid}/comments", json={"body": "Entrevista técnica muito boa."})
        self.assertEqual(c.status_code, 201)
        cid = c.json()["id"]
        detail = api.client.get(f"/api/v1/jobs/{jid}").json()
        self.assertEqual(detail["comments"][0]["nickname"], "MariaDev")
        self.assertTrue(detail["comments"][0]["is_mine"])

        # exportação e exclusão
        exp = api.client.get("/api/v1/account/export")
        self.assertEqual(exp.status_code, 200)
        self.assertEqual(exp.json()["comentarios"][0]["body"], "Entrevista técnica muito boa.")
        self.assertEqual(api.delete(f"/api/v1/comments/{cid}").status_code, 200)
        self.assertEqual(api.delete("/api/v1/account", json={"password": "errada"}).status_code, 403)
        self.assertEqual(api.delete("/api/v1/account", json={"password": "senha-bem-longa-1"}).status_code, 200)


class TurnstileTests(unittest.TestCase):
    def test_loader_and_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "ts.json"
            self.assertIsNone(load_turnstile(f))
            f.write_text('{"sitekey":"pub","secret":"sec"}')
            self.assertEqual(load_turnstile(f), {"sitekey": "pub", "secret": "sec"})

            app = create_public_app(
                str(Path(tmp) / "db.sqlite3"),
                users_db=str(Path(tmp) / "u.sqlite3"),
                secure_cookies=False,
                turnstile={"sitekey": "pub", "secret": "sec"},
                verify=lambda secret, token, ip="": secret == "sec" and token == "ok",
            )
            seed(str(Path(tmp) / "db.sqlite3"))
            api = ApiClientHelper(app)
            me = api.sync_csrf()
            self.assertEqual(me["turnstile_sitekey"], "pub")
            bad = api.post("/api/v1/auth/register", json={"email": "t@x.com", "password": "m9a2Kx", "nickname": "TurnUser", "accepted_terms": True, "turnstile_token": "no"})
            self.assertEqual(bad.status_code, 400)
            good = api.post("/api/v1/auth/register", json={"email": "t@x.com", "password": "m9a2Kx", "nickname": "TurnUser", "accepted_terms": True, "turnstile_token": "ok"})
            self.assertEqual(good.status_code, 200)
            csp = api.client.get("/").headers.get("Content-Security-Policy", "")
            self.assertIn("https://challenges.cloudflare.com", csp)


if __name__ == "__main__":
    unittest.main()
