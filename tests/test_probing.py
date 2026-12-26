import sqlite3
import threading
import unittest
from unittest import mock
from urllib.error import HTTPError

from jobfinder.ingestion.ats import ensure_schema, probing

NOW = 1_800_000_000.0


def database():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    ensure_schema(db)
    db.execute("CREATE TABLE companies (domain TEXT PRIMARY KEY, name TEXT, state TEXT)")
    db.executemany("INSERT INTO companies(domain,name) VALUES(?,?)", [("acme.com.br", "Acme"), ("beta.com.br", "Beta")])
    probing.ensure_marks(db, lambda: NOW)
    return db


def lane(ats):
    return probing.Lane("", ats, client=None, interval=0, clock=lambda: NOW)


class ProbingTest(unittest.TestCase):
    def test_grava_quadro_e_marca_cada_empresa(self):
        db = database()
        jobs = lambda client, slug: [{"url": "https://x"}] if slug == "acme" else []
        with mock.patch.dict(probing.ADAPTERS, {"lever": jobs}):
            self.assertEqual(lane("lever").step(db), 2)
            self.assertEqual(lane("lever").step(db), 0)
        self.assertEqual([tuple(r) for r in db.execute("SELECT ats,board FROM ats_boards")], [("lever", "acme")])
        self.assertEqual(probing.progress(db), {"lever": 2})

    def test_recusa_nao_marca_e_so_afeta_a_propria_fila(self):
        db = database()

        def refuse(client, slug):
            raise HTTPError("u", 429, "muitos pedidos", {}, None)

        stopped = lane("workable")
        stopped.stop = mock.Mock(spec=threading.Event, **{"is_set.return_value": False})
        with mock.patch.dict(probing.ADAPTERS, {"workable": refuse, "lever": lambda c, s: []}):
            self.assertEqual(stopped.step(db), 0)
            self.assertEqual(stopped.cooldown, probing.COOLDOWN)
            self.assertEqual(lane("lever").step(db), 2)
        self.assertEqual(probing.progress(db), {"lever": 2})

    def test_aproveita_so_sondagens_antigas_completas(self):
        db = database()
        db.execute("DELETE FROM ats_probe_marks")
        db.executemany("INSERT INTO ats_probes VALUES(?,?,'')",
                       [("acme.com.br", NOW - 3600), ("beta.com.br", NOW - 29 * 86400)])
        probing.ensure_marks(db, lambda: NOW)
        self.assertEqual([r["domain"] for r in probing.pending(db, "gupy", 10)], ["beta.com.br"])

    def test_descarta_quem_nao_respondeu(self):
        db = database()
        db.execute("UPDATE companies SET state='unreachable' WHERE domain='acme.com.br'")
        self.assertEqual([r["domain"] for r in probing.pending(db, "lever", 10)], ["beta.com.br"])


if __name__ == "__main__":
    unittest.main()
