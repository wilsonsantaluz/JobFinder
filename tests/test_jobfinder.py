import sqlite3
import unittest
from unittest.mock import Mock
from urllib.error import HTTPError
from jobfinder.domain.evidence import candidate, classify_application
from jobfinder.infra.http_client import check_url
from jobfinder.ingestion.legacy_greenhouse import SCHEMA, assess, scan_board

FORM = '<form><input name="email"><input name="resume" type="file"><button type="submit">Enviar</button></form>'

class JobFinderTests(unittest.TestCase):
    def test_closed_even_with_form(self):
        self.assertEqual(classify_application(FORM + "<p>Esta vaga não aceita mais candidaturas!</p>")[0], "closed")

    def test_confirmed_form(self):
        self.assertEqual(classify_application(FORM)[0], "confirmed")

    def test_generic_button_not_enough(self):
        self.assertEqual(classify_application("<button>Apply</button>")[0], "uncertain")

    def test_script_content_not_visible(self):
        self.assertEqual(classify_application("<script>vaga encerrada</script>" + FORM)[0], "confirmed")

    def test_formerly_blocked_domains_are_allowed_but_https_is_required(self):
        for url in ("https://vagas.solides.com.br/vaga/123", "https://empresa.gupy.io", "https://bairesdev.com", "https://jobol.com"):
            self.assertTrue(check_url(url))
        for url in ("http://empresa.gupy.io", "https://user:pw@empresa.gupy.io/"):
            with self.assertRaises(ValueError):
                check_url(url)

    def test_generalist(self):
        self.assertTrue(candidate("Full Stack Node React", "Remoto"))
        self.assertTrue(candidate("Engenheiro de Dados", "Brasil"))
        self.assertFalse(candidate("Banco de talentos Software", "Brasil"))

    def test_api_detail_404(self):
        client = Mock()
        client.json.side_effect = HTTPError("https://example.com", 404, "Not found", {}, None)
        self.assertEqual(assess(client, "https://example.com", "https://example.com")[0], "closed")

    def test_api_failure_does_not_close(self):
        db = sqlite3.connect(":memory:")
        db.executescript(SCHEMA)
        source = dict(company="Example", board="example", adapter="greenhouse", careers_url="https://example.com")
        client = Mock()
        client.json.side_effect = [
            {"jobs": [{"id": 1, "title": "Software Engineer", "location": {"name": "Brasil"}, "absolute_url": "https://example.com/1"}]},
            {"id": 1},
            OSError("timeout"),
            {"jobs": []},
        ]
        client.page.return_value = (FORM, "https://example.com/1")
        self.assertEqual(scan_board(db, client, source)["result"], "ok")
        self.assertEqual(db.execute("SELECT status FROM jobs").fetchone()[0], "confirmed")
        self.assertEqual(scan_board(db, client, source)["result"], "error")
        self.assertEqual(db.execute("SELECT status FROM jobs").fetchone()[0], "confirmed")
        self.assertEqual(scan_board(db, client, source)["result"], "ok")
        self.assertEqual(db.execute("SELECT status FROM jobs").fetchone()[0], "not_listed")
        db.close()

if __name__ == "__main__":
    unittest.main()
