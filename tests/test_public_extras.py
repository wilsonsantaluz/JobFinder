import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from jobfinder import paths
from jobfinder.api.public import PROJECT_URL, create_public_app
from jobfinder.infra import mailer
from tests.test_site import seed

MAIL = {"host": "smtp.invalid", "port": 587, "username": "robo@example.com", "password": "x", "to": "dono@example.com"}


class ExtrasTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db = Path(self.tmp.name) / "t.sqlite3"
        seed(str(db))
        self.app = create_public_app(db, per_minute=10000, users_db=Path(self.tmp.name) / "u.sqlite3", secure_cookies=False)
        self.client = TestClient(self.app)

    def tearDown(self):
        self.tmp.cleanup()

    def test_old_author_url_redirects_to_project(self):
        res = self.client.get("/sobre-mim", follow_redirects=False)
        self.assertEqual(res.status_code, 301)
        self.assertEqual(res.headers.get("Location"), PROJECT_URL)
        self.assertEqual(res.headers.get("Cache-Control"), "no-store")

    def test_photo_endpoint_removed(self):
        res = self.client.get("/wilson.jpg")
        self.assertEqual(res.status_code, 410)
        self.assertEqual(res.headers.get("Cache-Control"), "no-store")
        self.assertEqual(res.headers.get("Cloudflare-CDN-Cache-Control"), "no-store")
        self.assertFalse((paths.ASSETS_DIR / "wilson.jpg").exists())

    def test_removed_contact_endpoint(self):
        self.assertEqual(self.client.get("/contato").status_code, 404)
        self.assertEqual(self.client.post("/contato", json={"name": "Maria"}).status_code, 405)

    def test_security_headers_and_openapi(self):
        res = self.client.get("/api/v1/jobs")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(res.headers.get("X-Frame-Options"), "DENY")
        self.assertEqual(res.headers.get("Referrer-Policy"), "same-origin")
        self.assertIn("default-src 'none'", res.headers.get("Content-Security-Policy", ""))
        self.assertEqual(self.client.get("/openapi.json").status_code, 200)
        self.assertEqual(self.client.get("/docs").status_code, 200)

    def test_robots_and_sitemap(self):
        robots = self.client.get("/robots.txt").text
        self.assertIn("Disallow: /ir/", robots)
        self.assertIn("Sitemap: https://jobfinder.wrluz.com/sitemap.xml", robots)
        xml = self.client.get("/sitemap.xml").text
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


if __name__ == "__main__":
    unittest.main()
