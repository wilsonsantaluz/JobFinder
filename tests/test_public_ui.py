"""Presentation contracts; these tests deliberately require no browser or packages."""
from html.parser import HTMLParser
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.request import urlopen
from xml.etree import ElementTree

from jobfinder.web import public as publicsite
from tests.test_site import seed


class Tags(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.tags = []
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


class PublicUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory()
        db = str(Path(cls.temp.name) / "catalog.sqlite3")
        seed(db)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), publicsite.handler(db, per_minute=1000))
        Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.temp.cleanup()

    def get(self, path):
        with urlopen(self.base + path, timeout=5) as response:
            return response.headers, response.read().decode()

    def test_logo_favicon_and_csp(self):
        headers, body = self.get("/")
        self.assertIn('rel="icon" type="image/svg+xml" href="/brand.svg?v=', body)
        self.assertIn('src="/brand.svg?v=', body)
        self.assertNotIn("script-src", headers["Content-Security-Policy"])
        headers, svg = self.get("/brand.svg?v=" + publicsite.CSS_VERSION)
        self.assertEqual(headers["Content-Type"], "image/svg+xml")
        self.assertEqual(ElementTree.fromstring(svg).tag, "{http://www.w3.org/2000/svg}svg")
        self.assertNotIn("<script", svg.lower())

    def test_external_filter_controls_preserve_single_get_form(self):
        _, body = self.get("/?q=python&empresa=Acme&uf=SP&ordem=empresa")
        tags = Tags(body).tags
        forms = [attrs for tag, attrs in tags if tag == "form" and attrs.get("id") == "job-search"]
        self.assertEqual(len(forms), 1)
        self.assertEqual(forms[0]["method"], "get")
        selects = {attrs["name"] for tag, attrs in tags if tag == "select" and attrs.get("form") == "job-search"}
        self.assertEqual(selects, {"familia", "nivel", "modo", "pais", "uf", "cidade", "periodo", "ordem"})
        self.assertIn('name="empresa" value="Acme"', body)
        self.assertIn('value="empresa" selected', body)
        self.assertIn('aria-label="Remover filtro SP"', body)
        self.assertIn('aria-label="Buscar vagas"', body)
        details = [attrs for tag, attrs in tags if tag == "details" and attrs.get("class") == "filters"]
        self.assertEqual(len(details), 1)
        self.assertIn("open", details[0])
        self.assertIn('class="sidebar"', body)
        overview = [attrs for tag, attrs in tags if tag == "details" and attrs.get("class") == "hero-overview"]
        self.assertEqual(len(overview), 1)
        self.assertNotIn("open", overview[0])
        self.assertLess(body.index('class="hero-overview"'), body.index('id="job-search"'))
        self.assertLess(body.index('class="sidebar"'), body.index('class="filters"'))

    def test_public_pages_and_safe_filter_chips(self):
        for path in ("/", "/empresas", "/sobre", "/privacidade"):
            _, body = self.get(path)
            self.assertIn('id="conteudo"', body)
            self.assertIn('href="#conteudo"', body)
            self.assertIn('name="viewport"', body)
        _, body = self.get("/?empresa=%3Cscript%3Ealert(1)%3C/script%3E")
        self.assertNotIn("<script>", body)
        self.assertIn("&lt;script&gt;", body)
        self.assertIn("0 resultados", body)
