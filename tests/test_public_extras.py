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
        self.sent = []
        self.ok = True
        def sender(cfg, msg):
            self.sent.append(msg)
            return self.ok
        self.server, self.base = start(self.tmp.name, mail=MAIL, sender=sender)
    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.tmp.cleanup()

    def contact(self, b=None, **over):
        b = b or Browser(self.base)
        form = {"csrf": b.csrf("/sobre-mim"), "name": "Maria", "email": "maria@example.com", "message": "Olá, gostei muito do projeto!", "website": "", **over}
        return b.request("POST", "/contato", form)

    def test_about_page_photo_and_contact_email(self):
        b = Browser(self.base)
        st, r, page = b.request("GET", "/sobre-mim")
        self.assertEqual(st, 200)
        self.assertIn("wilsonluzdev@gmail.com", page)
        self.assertIn('src="/wilson.jpg"', page)
        self.assertIn("img-src 'self'", r.getheader("Content-Security-Policy"))
        st, r, _ = b.request("GET", "/wilson.jpg")
        self.assertEqual((st, r.getheader("Content-Type")), (200, "image/jpeg"))
        self.assertIn("max-age", r.getheader("Cache-Control"))
        self.assertIn("Sobre o autor", b.request("GET", "/")[2])
        self.assertIn("wilsonluzdev@gmail.com", b.request("GET", "/privacidade")[2])

    def test_contact_sends_mail_with_fixed_headers(self):
        st, _, body = self.contact(name="Maria\r\nBcc: alvo@x.com", email="maria@example.com")
        self.assertEqual(st, 200)
        self.assertIn("Mensagem enviada", body)
        msg = self.sent[0]
        self.assertEqual((msg["To"], msg["From"], msg["Reply-To"]), ("dono@example.com", "robo@example.com", "maria@example.com"))
        self.assertIsNone(msg["Bcc"])
        self.assertNotIn("\n", msg["Subject"])
        self.assertIn("Olá, gostei", msg.get_content())

    def test_contact_validation_honeypot_failure_and_limits(self):
        for over in ({"email": "sem-arroba"}, {"message": "curta"}, {"name": "x"}):
            self.assertEqual(self.contact(**over)[0], 400)
        self.assertEqual(self.sent, [])
        st, _, body = self.contact(website="http://spam")               # robô: finge sucesso e não envia
        self.assertEqual((st, "enviada" in body, self.sent), (200, True, []))
        self.ok = False
        st, _, body = self.contact()
        self.assertEqual(st, 502)
        self.assertIn("wilsonluzdev@gmail.com", body)
        self.ok = True
        self.sent.clear()
        # a tentativa que falhou também conta no limite (3 por hora por IP): protege o SMTP de martelada
        self.assertEqual([self.contact()[0] for _ in range(3)], [200, 200, 429])
        self.assertEqual(len(self.sent), 2)
        self.assertEqual(Browser(self.base).request("POST", "/contato", {"name": "a"})[0], 403)   # sem CSRF

    def test_css_is_versioned_and_email_not_obfuscated(self):
        b = Browser(self.base)
        page = b.request("GET", "/sobre-mim")[2]
        self.assertIn(f'/site.css?v={jfsite.CSS_VERSION}"', page)
        self.assertEqual(b.request("GET", f"/site.css?v={jfsite.CSS_VERSION}")[0], 200)
        self.assertIn("<!--email_off-->", page)                    # Cloudflare não deve trocar o e-mail por "[email protected]"
        self.assertIn("<!--email_off-->", b.request("GET", "/privacidade")[2])
        st, _, body = Browser(self.base).request("GET", "/cadastro")
        self.assertEqual(st, 200)

    def test_robots_and_sitemap(self):
        b = Browser(self.base)
        robots = b.request("GET", "/robots.txt")[2]
        self.assertIn("Disallow: /ir/", robots)
        self.assertIn("Sitemap: https://jobfinder.wrluz.com/sitemap.xml", robots)
        xml = b.request("GET", "/sitemap.xml")[2]
        self.assertIn("<loc>https://jobfinder.wrluz.com/vaga/", xml)
        self.assertIn("/sobre-mim", xml)
        self.assertNotIn("/conta", xml)


class ContactDisabledTests(unittest.TestCase):
    def test_no_smtp_means_no_form(self):
        with tempfile.TemporaryDirectory() as tmp:
            server, base = start(tmp)
            try:
                b = Browser(base)
                page = b.request("GET", "/sobre-mim")[2]
                self.assertNotIn('action="/contato"', page)
                self.assertIn("wilsonluzdev@gmail.com", page)
                form = {"csrf": b.csrf("/entrar"), "name": "Maria", "email": "m@example.com", "message": "mensagem longa o bastante"}
                self.assertEqual(b.request("POST", "/contato", form)[0], 503)
            finally:
                server.shutdown(); server.server_close()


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
