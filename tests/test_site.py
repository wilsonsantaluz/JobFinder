import itertools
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
from jobfinder.ingestion import ats
from jobfinder.web import public as jfsite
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

NICKS = (f"Pessoa{n}" for n in itertools.count())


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


class PlaceFilterTests(SiteTests):
    """Reaproveita o servidor da classe base (sem contas) para testar estado/cidade."""
    def test_uf_and_city_filters(self):
        self.assertIn("Engenheiro de Dados", self.get("/?uf=SP")[2])
        self.assertIn("1 resultado<", self.get("/?uf=SP")[2])
        self.assertIn("Mobile Developer", self.get("/?uf=PE&cidade=Recife")[2])
        self.assertIn("0 resultados", self.get("/?uf=PE&cidade=Curitiba")[2])
        self.assertIn("4 resultados", self.get("/?uf=XX")[2])      # UF inválida é ignorada
        body = self.get("/?uf=SP")[2]
        self.assertIn("São Paulo (1)", body)                       # cidades do estado escolhido
        self.assertIn("São Paulo – SP", body)
        data = json.loads(self.get("/api/vagas?uf=PE")[2])
        self.assertEqual((data["total"], data["items"][0]["city"], data["items"][0]["uf"]), (1, "Recife", "PE"))
    def test_search_finds_state_name_without_accent(self):
        self.assertIn("Engenheiro de Dados", self.get("/?q=sao+paulo")[2])
    test_home_lists_only_tech_and_escapes_html = test_accent_insensitive_search_and_filters = test_new_badge_only_for_post_baseline = None
    test_json_feed_detail_and_404 = test_methods_and_sql_injection_attempts = test_health_and_companies = test_stale_postings_hidden = None

class Browser:
    """Cliente mínimo com jar de cookies, sem seguir redirecionamentos."""
    def __init__(self, base, origin=True):
        self.base, self.cookies, self.origin = base, {}, origin
    def request(self, method, path, form=None, headers=None):
        import http.client
        from urllib.parse import urlencode, urlsplit
        host = urlsplit(self.base)
        conn = http.client.HTTPConnection(host.hostname, host.port, timeout=5)
        hdr = dict(headers or {})
        if self.cookies:
            hdr["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        body = None
        if form is not None:
            body = urlencode(form)
            hdr["Content-Type"] = "application/x-www-form-urlencoded"
            if self.origin:
                hdr.setdefault("Origin", self.base)
        conn.request(method, path, body=body, headers=hdr)
        r = conn.getresponse()
        data = r.read().decode("utf-8", "replace")
        for h, v in r.getheaders():
            if h.lower() == "set-cookie":
                name, _, rest = v.partition("=")
                value = rest.split(";")[0]
                if "Max-Age=0" in v:
                    self.cookies.pop(name, None)
                else:
                    self.cookies[name] = value
        conn.close()
        return r.status, r, data
    def csrf(self, path):
        import re
        return re.search(r'name="csrf" value="([^"]+)"', self.request("GET", path)[2]).group(1)

class AccountFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.path = str(Path(cls.tmp.name) / "t.sqlite3")
        seed(cls.path)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), jfsite.handler(cls.path, per_minute=10000, users_db=str(Path(cls.tmp.name) / "u.sqlite3"), secure_cookies=False, register_per_hour=1000))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"
        db = sqlite3.connect(cls.path); cls.job_id = db.execute("SELECT id FROM postings WHERE ext_id='1'").fetchone()[0]; db.close()
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.tmp.cleanup()

    def signup(self, email, password="senha-bem-longa-1"):
        b = Browser(self.base)
        st, r, body = b.request("POST", "/cadastro", {"csrf": b.csrf("/cadastro"), "email": email, "password": password, "aceito": "1", "nickname": next(NICKS)})
        return b, st, body

    def test_register_shows_recovery_code_once_and_sets_safe_cookie(self):
        b, st, body = self.signup("novo@example.com")
        self.assertEqual(st, 200)
        self.assertRegex(body, r"[A-Z2-7]{6}-[A-Z2-7]{6}-[A-Z2-7]{6}-[A-Z2-7]{6}")
        self.assertIn("jf_session", b.cookies)
        st, r, _ = b.request("POST", "/cadastro", {"csrf": b.csrf("/conta") if False else "x", "email": "a@a.com"})
        self.assertEqual(st, 403)

    def test_six_character_password_and_recovery(self):
        import re
        b, st, body = self.signup("six@example.com", "m9a2Kx")
        self.assertEqual(st, 200)
        code = re.search(r"[A-Z2-7]{6}(?:-[A-Z2-7]{6}){3}", body).group(0)
        anon = Browser(self.base)
        page = anon.request("GET", "/cadastro")[2]
        self.assertIn('minlength="6"', page)
        self.assertIn("Senha (mínimo 6 caracteres)", page)
        self.assertEqual(anon.request("POST", "/entrar", {"csrf": anon.csrf("/entrar"), "email": "six@example.com", "password": "m9a2Kx"})[0], 303)
        fresh = Browser(self.base)
        self.assertIn("Nova senha (mínimo 6 caracteres)", fresh.request("GET", "/recuperar")[2])
        st, _, _ = fresh.request("POST", "/recuperar", {"csrf": fresh.csrf("/recuperar"), "email": "six@example.com", "code": code, "password": "a3n8Bq"})
        self.assertEqual(st, 200)
        self.assertEqual(b.request("GET", "/conta")[0], 303)  # recuperação revoga sessões anteriores
        new = Browser(self.base)
        self.assertEqual(new.request("POST", "/entrar", {"csrf": new.csrf("/entrar"), "email": "six@example.com", "password": "a3n8Bq"})[0], 303)

    def test_expired_auth_form_reissued_without_password(self):
        import re
        b = Browser(self.base)
        payload = {"csrf": "expired", "email": "retry@example.com", "password": "m4a7Nk", "aceito": "1", "nickname": "Retry Test", "next": "/?q=python"}
        st, r, body = b.request("POST", "/cadastro", payload)
        self.assertEqual(st, 403)
        self.assertIn("text/html", r.getheader("Content-Type"))
        self.assertEqual(r.getheader("Cache-Control"), "no-store")
        self.assertEqual(r.getheader("Cloudflare-CDN-Cache-Control"), "no-store")
        self.assertIn('value="retry@example.com"', body)
        self.assertIn('value="Retry Test"', body)
        self.assertNotIn("m4a7Nk", body)
        self.assertNotIn("jf_session", b.cookies)
        csrf = re.search(r'name="csrf" value="([^"]+)"', body).group(1)
        self.assertNotEqual(csrf, "expired")
        self.assertEqual(b.request("POST", "/cadastro", {**payload, "csrf": csrf})[0], 200)
        b = Browser(self.base)
        for path in ("/entrar", "/recuperar"):
            st, r, body = b.request("POST", path, {"csrf": "expired", "email": "retry@example.com", "password": "m4a7Nk"})
            self.assertEqual(st, 403)
            self.assertIn('name="csrf"', body)
            self.assertIn('value="retry@example.com"', body)
            self.assertNotIn("m4a7Nk", body)

    def test_proxy_public_origin_and_reject_cross_origin(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), jfsite.handler(self.path, trust_proxy=True, per_minute=1000, users_db=str(Path(self.tmp.name) / "proxied.sqlite3"), secure_cookies=False))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            b = Browser(f"http://127.0.0.1:{server.server_port}")
            public = {"Host": "site:18770", "Origin": jfsite.PUBLIC_URL, "Sec-Fetch-Site": "same-origin"}
            _, headers, page = b.request("GET", "/cadastro", headers=public)
            self.assertIn("Criar conta", page)
            self.assertEqual(headers.getheader("Referrer-Policy"), "same-origin")
            form = {"csrf": b.csrf("/cadastro"), "email": "proxy@example.com", "password": "k3R6ta", "aceito": "1", "nickname": "Proxy Test"}
            for origin in ("https://evil.example", "http://jobfinder.wrluz.com", "https://jobfinder.wrluz.com:8443", "null"):
                st, _, _ = b.request("POST", "/cadastro", form, headers={**public, "Origin": origin, "X-Forwarded-Host": "evil.example"})
                self.assertEqual(st, 403)
                self.assertNotIn("jf_session", b.cookies)
            self.assertEqual(b.request("POST", "/cadastro", form, headers=public)[0], 200)
            self.assertEqual(b.request("POST", "/sair", {"csrf": b.csrf("/")}, headers=public)[0], 303)
            self.assertEqual(b.request("POST", "/entrar", {"csrf": b.csrf("/entrar"), "email": "proxy@example.com", "password": "k3R6ta"}, headers=public)[0], 303)
            self.assertEqual(b.request("GET", "/conta", headers=public)[0], 200)
        finally:
            server.shutdown(); server.server_close()

    def test_cookie_flags(self):
        b = Browser(self.base)
        _, r, _ = b.request("POST", "/cadastro", {"csrf": b.csrf("/cadastro"), "email": "flags@example.com", "password": "senha-bem-longa-1", "aceito": "1", "nickname": next(NICKS)})
        cookie = r.getheader("Set-Cookie")
        self.assertIn("HttpOnly", cookie); self.assertIn("SameSite=Lax", cookie)
        secure = ThreadingHTTPServer(("127.0.0.1", 0), jfsite.handler(self.path, users_db=str(Path(self.tmp.name) / "u2.sqlite3")))
        threading.Thread(target=secure.serve_forever, daemon=True).start()
        try:
            sb = Browser(f"http://127.0.0.1:{secure.server_port}")
            _, r, _ = sb.request("POST", "/cadastro", {"csrf": sb.csrf("/cadastro"), "email": "s@example.com", "password": "senha-bem-longa-1", "aceito": "1", "nickname": next(NICKS)})
            self.assertIn("Secure", r.getheader("Set-Cookie"))
        finally:
            secure.shutdown(); secure.server_close()

    def test_validation_errors_and_terms(self):
        b = Browser(self.base)
        f = lambda **kw: {"csrf": b.csrf("/cadastro"), "email": "v@example.com", "password": "senha-bem-longa-1", "aceito": "1", "nickname": next(NICKS), **kw}
        self.assertIn("pelo menos", b.request("POST", "/cadastro", f(password="curta"))[2])
        self.assertIn("e-mail válido", b.request("POST", "/cadastro", f(email="xx"))[2])
        self.assertIn("aceitar a política", b.request("POST", "/cadastro", f(aceito=""))[2])
        self.assertNotIn("jf_session", b.cookies)
        b2, st, _ = self.signup("dup@example.com")
        self.assertIn("já está cadastrado", self.signup("DUP@example.com")[2])

    def test_account_layout_and_empty_tabs(self):
        b, st, _ = self.signup("layout-account@example.com")
        self.assertEqual(st, 200)
        for path, hint in (("/conta", "As vagas que você abrir"), ("/conta?aba=candidaturas", "As vagas que você marcar")):
            st, _, body = b.request("GET", path)
            self.assertEqual(st, 200)
            for cls in ("account-layout", "account-profile", "account-activity", "account-items", "account-data", "account-delete"):
                self.assertIn(f'class="{cls}"', body)
            self.assertIn(hint, body)
            self.assertIn('href="/conta/exportar"', body)
            self.assertIn('action="/conta/excluir"', body)
            self.assertIn('action="/conta/apelido"', body)

    def test_login_logout_and_open_redirect_protection(self):
        self.signup("login@example.com")
        b = Browser(self.base)
        st, r, body = b.request("POST", "/entrar", {"csrf": b.csrf("/entrar"), "email": "login@example.com", "password": "errada-errada-1"})
        self.assertEqual(st, 401); self.assertIn("incorretos", body); self.assertNotIn("jf_session", b.cookies)
        st, r, _ = b.request("POST", "/entrar", {"csrf": b.csrf("/entrar"), "email": "login@example.com", "password": "senha-bem-longa-1", "next": "//evil.com/x"})
        self.assertEqual((st, r.getheader("Location")), (303, "/"))
        self.assertEqual(b.request("GET", "/conta")[0], 200)
        st, r, _ = b.request("POST", "/sair", {"csrf": b.csrf("/")})
        self.assertEqual(st, 303); self.assertNotIn("jf_session", b.cookies)
        st, r, _ = b.request("GET", "/conta")
        self.assertEqual((st, r.getheader("Location")), (303, "/entrar?next=%2Fconta"))

    def test_csrf_and_origin_enforced(self):
        b, _, _ = self.signup("csrf@example.com")
        self.assertEqual(b.request("POST", "/sair", {"csrf": "forjado"})[0], 403)
        self.assertEqual(b.request("POST", "/sair", {"csrf": b.csrf("/")}, headers={"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(b.request("POST", "/sair", {"csrf": b.csrf("/")}, headers={"Sec-Fetch-Site": "cross-site"})[0], 403)
        self.assertIn("jf_session", b.cookies)                       # nada disso derrubou a sessão
        # token de outra sessão não vale
        other, _, _ = self.signup("csrf2@example.com")
        self.assertEqual(b.request("POST", "/sair", {"csrf": other.csrf("/")})[0], 403)

    def test_history_click_applied_and_privacy_between_users(self):
        a, _, _ = self.signup("hist@example.com")
        self.assertIn("0 resultado" if False else "Nada por aqui", a.request("GET", "/conta")[2])
        a.request("GET", f"/vaga/{self.job_id}")
        st, r, _ = a.request("GET", f"/ir/{self.job_id}")
        self.assertEqual(st, 302); self.assertTrue(r.getheader("Location").startswith("https://job-boards.greenhouse.io/"))
        self.assertEqual(r.getheader("Cache-Control"), "no-store")
        body = a.request("GET", "/conta")[2]
        self.assertIn("Engenheiro de Dados", body); self.assertIn("abriu no site da empresa", body); self.assertIn("Ainda aberta", body)
        self.assertIn("Você já viu", a.request("GET", "/")[2])
        # marcar candidatura
        st, r, _ = a.request("POST", f"/vaga/{self.job_id}/candidatura", {"csrf": a.csrf("/"), "marcar": "1"})
        self.assertEqual((st, r.getheader("Location")), (303, f"/vaga/{self.job_id}"))
        self.assertIn("Você marcou que se candidatou", a.request("GET", f"/vaga/{self.job_id}")[2])
        self.assertIn("Engenheiro de Dados", a.request("GET", "/conta?aba=candidaturas")[2])
        # outro usuário não vê nada
        b, _, _ = self.signup("hist2@example.com")
        self.assertIn("Nada por aqui", b.request("GET", "/conta")[2])
        self.assertNotIn("Você já viu", b.request("GET", "/")[2])
        # anônimo: /ir redireciona sem registrar e sem erro
        anon = Browser(self.base)
        self.assertEqual(anon.request("GET", f"/ir/{self.job_id}")[0], 302)
        self.assertEqual(anon.request("GET", "/ir/999999")[0], 404)
        self.assertEqual(anon.request("POST", f"/vaga/{self.job_id}/candidatura", {"csrf": anon.csrf("/entrar"), "marcar": "1"})[0], 303)

    def test_no_cache_leak_between_users(self):
        anon = Browser(self.base)
        first = anon.request("GET", f"/vaga/{self.job_id}")[2]
        self.assertIn("Crie uma conta gratuita", first)
        user, _, _ = self.signup("cache@example.com")
        mine = user.request("GET", f"/vaga/{self.job_id}")[2]
        self.assertIn("Você viu esta vaga", mine)
        self.assertNotIn("cache@example.com", anon.request("GET", f"/vaga/{self.job_id}")[2])
        self.assertNotIn("Você viu esta vaga", anon.request("GET", f"/vaga/{self.job_id}")[2])
        _, r, _ = user.request("GET", "/")
        self.assertEqual(r.getheader("Cache-Control"), "no-store")
        _, r, _ = anon.request("GET", "/sobre")
        self.assertEqual(r.getheader("Cache-Control"), "public, max-age=60")

    def test_recovery_flow(self):
        import re
        b, _, body = self.signup("rec@example.com")
        code = re.search(r"[A-Z2-7]{6}-[A-Z2-7]{6}-[A-Z2-7]{6}-[A-Z2-7]{6}", body).group(0)
        c = Browser(self.base)
        bad = c.request("POST", "/recuperar", {"csrf": c.csrf("/recuperar"), "email": "rec@example.com", "code": "AAAAAA-AAAAAA-AAAAAA-AAAAAA", "password": "nova-senha-longa-9"})
        self.assertEqual(bad[0], 400); self.assertNotIn("jf_session", c.cookies)
        ok = c.request("POST", "/recuperar", {"csrf": c.csrf("/recuperar"), "email": "rec@example.com", "code": code, "password": "nova-senha-longa-9"})
        self.assertEqual(ok[0], 200); self.assertIn("jf_session", c.cookies)
        self.assertEqual(b.request("GET", "/conta")[0], 303)         # sessão antiga foi derrubada
        d = Browser(self.base)
        self.assertEqual(d.request("POST", "/entrar", {"csrf": d.csrf("/entrar"), "email": "rec@example.com", "password": "nova-senha-longa-9"})[0], 303)

    def test_export_and_delete_account(self):
        b, _, _ = self.signup("del@example.com")
        b.request("GET", f"/vaga/{self.job_id}")
        st, r, data = b.request("GET", "/conta/exportar")
        dump = json.loads(data)
        self.assertEqual(dump["conta"]["email"], "del@example.com"); self.assertEqual(len(dump["historico"]), 1)
        self.assertIn("attachment", r.getheader("Content-Disposition")); self.assertNotIn("pw_hash", data)
        self.assertEqual(b.request("POST", "/conta/excluir", {"csrf": b.csrf("/"), "password": "errada-errada-1"})[0], 403)
        self.assertEqual(b.request("GET", "/conta")[0], 200)
        st, _, body = b.request("POST", "/conta/excluir", {"csrf": b.csrf("/"), "password": "senha-bem-longa-1"})
        self.assertEqual(st, 200); self.assertIn("Conta excluída", body)
        c = Browser(self.base)
        self.assertEqual(c.request("POST", "/entrar", {"csrf": c.csrf("/entrar"), "email": "del@example.com", "password": "senha-bem-longa-1"})[0], 401)

    def test_brute_force_is_throttled(self):
        self.signup("brute@example.com")
        b = Browser(self.base)
        codes = [b.request("POST", "/entrar", {"csrf": b.csrf("/entrar"), "email": "brute@example.com", "password": f"chute-errado-{i}"})[0] for i in range(10)]
        self.assertEqual(codes[:8], [401] * 8)
        self.assertEqual(codes[8:], [429, 429])
        # mesmo com a senha certa, a conta fica bloqueada durante a janela
        self.assertEqual(b.request("POST", "/entrar", {"csrf": b.csrf("/entrar"), "email": "brute@example.com", "password": "senha-bem-longa-1"})[0], 429)

    def test_signup_is_rate_limited_per_ip(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), jfsite.handler(self.path, users_db=str(Path(self.tmp.name) / "u3.sqlite3"), secure_cookies=False, register_per_hour=2))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            codes = []
            for i in range(4):
                b = Browser(f"http://127.0.0.1:{srv.server_port}")
                codes.append(b.request("POST", "/cadastro", {"csrf": b.csrf("/cadastro"), "email": f"r{i}@example.com", "password": "senha-bem-longa-1", "aceito": "1", "nickname": next(NICKS)})[0])
            self.assertEqual(codes, [200, 200, 429, 429])
        finally:
            srv.shutdown(); srv.server_close()

    def test_accounts_disabled_means_no_account_routes(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), jfsite.handler(self.path))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            b = Browser(f"http://127.0.0.1:{srv.server_port}")
            for path in ("/entrar", "/cadastro", "/conta"):
                self.assertEqual(b.request("GET", path)[0], 404)
            self.assertEqual(b.request("POST", "/entrar", {"csrf": "x"})[0], 405)
            self.assertNotIn("Entrar", b.request("GET", "/")[2])
        finally:
            srv.shutdown(); srv.server_close()


class CommentSiteTests(AccountFlowTests):
    """Reaproveita servidor e helpers; testa apelido, comentários e moderação pelo site."""
    def user(self, email):
        b, st, _ = self.signup(email)
        self.assertEqual(st, 200)
        return b
    def comment(self, b, text):
        return b.request("POST", f"/vaga/{self.job_id}/comentar", {"csrf": b.csrf(f"/vaga/{self.job_id}"), "body": text})
    for _name in [n for n in dir(AccountFlowTests) if n.startswith("test_")]:
        locals()[_name] = None

    def test_signup_requires_nickname_and_rejects_duplicate(self):
        b = Browser(self.base)
        base = {"csrf": b.csrf("/cadastro"), "email": "semnick@example.com", "password": "senha-bem-longa-1", "aceito": "1"}
        self.assertIn("apelido", b.request("POST", "/cadastro", base)[2])
        b2, st, _ = self.signup("dup1@example.com")
        nick = self.nick_of(b2)
        st, _, body = Browser(self.base).request("POST", "/cadastro", {**base, "csrf": Browser(self.base).csrf("/cadastro"), "email": "dup2@example.com", "nickname": nick.upper()})
        self.assertEqual(st, 400)
    def nick_of(self, b):
        import re
        return re.search(r"Apelido: ([^<]+)</summary>", b.request("GET", "/conta")[2]).group(1)

    def test_comment_flow_xss_links_and_visibility(self):
        a = self.user("coment1@example.com")
        st, r, _ = self.comment(a, "Processo <b>rápido</b> & justo")
        self.assertEqual((st, r.getheader("Location")), (303, f"/vaga/{self.job_id}#comentarios"))
        page = Browser(self.base).request("GET", f"/vaga/{self.job_id}")[2]               # anônimo também lê
        self.assertIn("Processo &lt;b&gt;rápido&lt;/b&gt; &amp; justo", page)
        self.assertNotIn("<b>rápido</b>", page)
        self.assertNotIn("coment1@example.com", page)
        self.assertIn("para comentar", page)
        st, _, body = self.comment(a, "veja meu site https://golpe.com")
        self.assertEqual(st, 400)
        self.assertIn("Links", body)
        self.assertEqual(Browser(self.base).request("POST", f"/vaga/{self.job_id}/comentar", {"body": "anônimo tentando"})[0], 403)
        self.assertEqual(self.comment(a, "x")[0], 400)
        self.assertEqual(self.comment(a, "texto repetido de propósito")[0], 303)
        st, _, body = self.comment(a, "texto repetido de propósito")                # duplicado é rejeitado
        self.assertEqual(st, 400)
        self.assertIn("já publicou", body)

    def test_delete_own_and_report_others(self):
        a, b = self.user("coment2@example.com"), self.user("coment3@example.com")
        self.comment(a, "comentário do autor A")
        page = b.request("GET", f"/vaga/{self.job_id}")[2]
        import re
        cid = re.search(r"/comentario/(\d+)/denunciar(?:(?!</article>).)*comentário do autor A", page, re.S).group(1)
        nxt = f"/vaga/{self.job_id}#comentarios"
        self.assertEqual(b.request("POST", f"/comentario/{cid}/excluir", {"csrf": b.csrf("/"), "next": nxt})[0], 303)
        self.assertIn("comentário do autor A", a.request("GET", f"/vaga/{self.job_id}")[2])      # não é dono: não apagou
        self.assertIn(f"/comentario/{cid}/excluir", a.request("GET", f"/vaga/{self.job_id}")[2])  # dono vê Excluir
        self.assertEqual(a.request("POST", f"/comentario/{cid}/excluir", {"csrf": a.csrf("/"), "next": nxt})[0], 303)
        self.assertNotIn("comentário do autor A", a.request("GET", f"/vaga/{self.job_id}")[2])
        self.assertEqual(b.request("POST", "/comentario/abc/denunciar", {"csrf": b.csrf("/")})[0], 303)

    def test_comment_without_nickname_and_nickname_change(self):
        a = self.user("coment4@example.com")
        from contextlib import closing
        with closing(sqlite3.connect(str(Path(self.tmp.name) / "u.sqlite3"))) as db:
            db.execute("UPDATE users SET nickname='',nick_key='' WHERE email='coment4@example.com'")
            db.commit()
        self.assertIn("apelido público", a.request("GET", f"/vaga/{self.job_id}")[2])
        self.assertEqual(self.comment(a, "tentando sem apelido")[0], 400)
        st, r, _ = a.request("POST", "/conta/apelido", {"csrf": a.csrf("/conta"), "nickname": "Novo Apelido"})
        self.assertEqual(st, 303)
        self.assertEqual(self.comment(a, "agora com apelido")[0], 303)
        self.assertIn("Novo Apelido", a.request("GET", f"/vaga/{self.job_id}")[2])      # anônimos veem após o cache de 30 s
        self.assertEqual(a.request("POST", "/conta/apelido", {"csrf": a.csrf("/conta"), "nickname": "ab"})[0], 400)

    def test_comment_badge_on_home_and_export(self):
        a = self.user("coment5@example.com")
        self.comment(a, "comentário para o contador")
        self.assertIn("💬", Browser(self.base).request("GET", "/")[2])
        self.assertIn("comentário para o contador", a.request("GET", "/conta/exportar")[2])


class TurnstileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "t.sqlite3")
        seed(self.path)
        self.calls = []
        def fake(secret, token, ip=""):
            self.calls.append((secret, token))
            return token == "bom"
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), jfsite.handler(self.path, per_minute=10000, users_db=str(Path(self.tmp.name) / "u.sqlite3"),
                                          secure_cookies=False, register_per_hour=1000, turnstile={"sitekey": "SITE123", "secret": "SEC456"}, verify=fake))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"
    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.tmp.cleanup()

    def test_widget_csp_and_verification(self):
        b = Browser(self.base)
        st, r, page = b.request("GET", "/cadastro")
        self.assertIn('data-sitekey="SITE123"', page)
        self.assertIn("challenges.cloudflare.com/turnstile/v0/api.js", page)
        self.assertIn("script-src https://challenges.cloudflare.com", r.getheader("Content-Security-Policy"))
        self.assertNotIn("challenges.cloudflare.com", Browser(self.base).request("GET", "/entrar")[1].getheader("Content-Security-Policy"))
        self.assertNotIn("script-src", Browser(self.base).request("GET", "/")[1].getheader("Content-Security-Policy"))
        form = {"csrf": b.csrf("/cadastro"), "email": "ts@example.com", "password": "senha-bem-longa-1", "aceito": "1", "nickname": "Turno Um"}
        for token in (None, "ruim"):
            st, r, body = b.request("POST", "/cadastro", {**form, **({"cf-turnstile-response": token} if token else {})})
            self.assertEqual(st, 400)
            self.assertIn("pessoa", body)
            self.assertIn("script-src https://challenges.cloudflare.com", r.getheader("Content-Security-Policy"))   # re-renderizado com widget
        st, r, _ = b.request("POST", "/cadastro", {**form, "cf-turnstile-response": "bom"})
        self.assertEqual(st, 200)
        self.assertEqual(self.calls[-1], ("SEC456", "bom"))
        self.assertNotIn("cf-turnstile", Browser(self.base).request("GET", "/entrar")[2])

    def test_disabled_without_keys_and_loader(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), jfsite.handler(self.path, per_minute=10000, users_db=str(Path(self.tmp.name) / "u2.sqlite3"), secure_cookies=False))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            page = Browser(f"http://127.0.0.1:{server.server_port}").request("GET", "/cadastro")
            self.assertNotIn("cf-turnstile", page[2])
            self.assertNotIn("script-src", page[1].getheader("Content-Security-Policy"))
        finally:
            server.shutdown(); server.server_close()
        f = Path(self.tmp.name) / "ts.json"
        self.assertIsNone(jfsite.load_turnstile(f))
        f.write_text("lixo"); self.assertIsNone(jfsite.load_turnstile(f))
        f.write_text('{"sitekey":"a"}'); self.assertIsNone(jfsite.load_turnstile(f))
        f.write_text('{"sitekey":"a","secret":"b"}'); self.assertEqual(jfsite.load_turnstile(f), {"sitekey": "a", "secret": "b"})
        self.assertFalse(jfsite.turnstile_verify("s", ""))                      # sem token nem consulta rede

if __name__ == "__main__":
    unittest.main()
