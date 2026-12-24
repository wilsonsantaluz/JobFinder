import socket
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
import mailer
import publicsite as jfsite
from tests.test_site import Browser, seed

MAIL = {"host": "smtp.invalid", "port": 587, "username": "robo@example.com", "password": "x", "to": "dono@example.com"}


def start(tmp, **kw):
    path = str(Path(tmp) / "t.sqlite3")
    if not Path(path).exists():
        seed(path)
    server = jfsite.BoundedServer(("127.0.0.1", 0), jfsite.handler(path, per_minute=10000, users_db=str(Path(tmp) / "u.sqlite3"), secure_cookies=False, **kw))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}"


class ExtrasTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.server, self.base = start(self.tmp.name)

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.tmp.cleanup()

    def test_navigation_links_only_to_project(self):
        b = Browser(self.base)
        for path in ("/", "/empresas", "/sobre", "/privacidade", "/entrar", "/cadastro"):
            st, _, page = b.request("GET", path)
            self.assertEqual(st, 200)
            self.assertIn('href="' + jfsite.PROJECT_URL + '"', page)
            self.assertNotIn('href="/sobre-mim"', page)
            self.assertNotIn("Sobre o autor", page)
            self.assertNotIn("Quem faz", page)
            self.assertNotIn('src="/wilson.jpg"', page)
            self.assertNotIn("mailto:", page)
            self.assertNotIn('href="https://wrluz.com/"', page)
            self.assertNotIn('href="https://github.com/wilsonsantaluz"', page)

    def test_old_author_url_redirects_to_project(self):
        st, r, body = Browser(self.base).request("GET", "/sobre-mim")
        self.assertEqual(st, 301)
        self.assertEqual(r.getheader("Location"), jfsite.PROJECT_URL)
        self.assertEqual(r.getheader("Cache-Control"), "no-store")
        self.assertEqual(body, "")

    def test_photo_endpoint_removed(self):
        st, r, body = Browser(self.base).request("GET", "/wilson.jpg")
        self.assertEqual(st, 410)
        self.assertEqual(r.getheader("Cache-Control"), "no-store")
        self.assertEqual(r.getheader("Cloudflare-CDN-Cache-Control"), "no-store")
        self.assertNotEqual(r.getheader("Content-Type"), "image/jpeg")
        self.assertFalse((Path(jfsite.__file__).with_name("assets") / "wilson.jpg").exists())

    def test_removed_contact_endpoint(self):
        b = Browser(self.base)
        form = {"csrf": b.csrf("/entrar"), "name": "Maria", "email": "m@example.com", "message": "mensagem"}
        self.assertEqual(b.request("POST", "/contato", form)[0], 405)
        self.assertEqual(b.request("GET", "/contato")[0], 404)
        _, _, privacy = b.request("GET", "/privacidade")
        self.assertIn("Minha conta", privacy)
        self.assertNotIn('action="/contato"', privacy)

    def test_css_is_versioned_and_security_headers(self):
        b = Browser(self.base)
        st, r, page = b.request("GET", "/")
        self.assertEqual(st, 200)
        self.assertIn("img-src 'self'", r.getheader("Content-Security-Policy"))
        self.assertIn(f'/site.css?v={jfsite.CSS_VERSION}"', page)
        self.assertEqual(b.request("GET", f"/site.css?v={jfsite.CSS_VERSION}")[0], 200)
        self.assertEqual(b.request("GET", "/cadastro")[0], 200)

    def test_robots_and_sitemap(self):
        b = Browser(self.base)
        robots = b.request("GET", "/robots.txt")[2]
        self.assertIn("Disallow: /ir/", robots)
        self.assertIn("Sitemap: https://jobfinder.wrluz.com/sitemap.xml", robots)
        xml = b.request("GET", "/sitemap.xml")[2]
        self.assertIn("<loc>https://jobfinder.wrluz.com/vaga/", xml)
        self.assertNotIn("/sobre-mim", xml)
        self.assertNotIn("/wilson.jpg", xml)
        self.assertNotIn("/conta", xml)


class MailerTests(unittest.TestCase):
    def test_load_and_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "smtp.json"
            self.assertIsNone(mailer.load_smtp(f))
            f.write_text('{"username":"a@x.com","password":"abcd efgh ijkl mnop","to":"b@x.com"}')
            cfg = mailer.load_smtp(f)
            self.assertEqual((cfg["host"], cfg["port"], cfg["password"]), ("smtp.gmail.com", 587, "abcdefghijklmnop"))
            f.write_text('{"username":"a@x.com"}')
            self.assertIsNone(mailer.load_smtp(f))
        self.assertFalse(mailer.send({"host": "127.0.0.1", "port": 1, "username": "a", "password": "b", "to": "c"}, mailer.build(MAIL, "n", "e@x.com", "m")))


class LoadSheddingTests(unittest.TestCase):
    def test_excess_connections_get_503_and_slow_ones_time_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "t.sqlite3"); seed(path)
            server = jfsite.BoundedServer(("127.0.0.1", 0), jfsite.handler(path, per_minute=10000), limit=2)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            port = server.server_port
            held = [socket.create_connection(("127.0.0.1", port)) for _ in range(2)]   # ocupam as 2 vagas sem enviar nada
            try:
                time.sleep(0.3)
                s = socket.create_connection(("127.0.0.1", port))
                s.sendall(b"GET /health HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
                self.assertIn(b"503", s.recv(200))
                s.close()
                for h in held:
                    h.close()                                    # liberam as vagas
                time.sleep(0.5)
                s = socket.create_connection(("127.0.0.1", port))
                s.sendall(b"GET /health HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
                self.assertIn(b"200", s.recv(200))
                s.close()
            finally:
                server.shutdown(); server.server_close()
        self.assertEqual(jfsite.IDLE_TIMEOUT, 15)


if __name__ == "__main__":
    unittest.main()
