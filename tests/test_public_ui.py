"""Contratos de apresentação SPA, SEO (OpenGraph/JSON-LD), favicon SVG e CSP."""
import json
import re
import sqlite3
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

from fastapi.testclient import TestClient

from jobfinder.api.public import create_public_app
from tests.test_site import seed


class PublicUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.db = str(Path(cls.temp.name) / "catalog.sqlite3")
        seed(cls.db)
        cls.client = TestClient(create_public_app(cls.db, per_minute=1000))

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_logo_and_spa_csp(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        csp = res.headers.get("Content-Security-Policy", "")
        self.assertIn("script-src 'self'", csp)
        self.assertIn("style-src 'self' 'unsafe-inline'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        svg_res = self.client.get("/brand.svg")
        self.assertEqual(svg_res.status_code, 200)
        self.assertIn("image/svg+xml", svg_res.headers.get("Content-Type", ""))
        self.assertEqual(ElementTree.fromstring(svg_res.text).tag, "{http://www.w3.org/2000/svg}svg")
        self.assertNotIn("<script", svg_res.text.lower())

    def test_spa_routes_and_seo_meta_injection(self):
        for path in ("/", "/empresas", "/sobre", "/privacidade", "/entrar", "/cadastro", "/recuperar", "/conta"):
            res = self.client.get(path)
            self.assertEqual(res.status_code, 200, path)
            self.assertIn('property="og:title"', res.text)
            self.assertIn('rel="canonical"', res.text)

        con = sqlite3.connect(self.db)
        job_id = con.execute("SELECT id FROM postings WHERE ext_id='2'").fetchone()[0]
        con.close()
        detail = self.client.get(f"/vaga/{job_id}")
        self.assertEqual(detail.status_code, 200)
        self.assertNotIn("<script>alert(1)</script>", detail.text)
        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', detail.text, re.S)
        self.assertIsNotNone(m)
        payload = json.loads(m.group(1).replace("<\\/", "</"))
        self.assertEqual(payload["@type"], "JobPosting")
        self.assertIn("Software Engineer", payload["title"])

        self.assertEqual(self.client.get("/vaga/999999").status_code, 404)
        self.assertEqual(self.client.get("/rota-inexistente").status_code, 404)


if __name__ == "__main__":
    unittest.main()
