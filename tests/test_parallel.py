import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError

from jobfinder.ingestion import ats
from jobfinder.ingestion.catalog import connect
from jobfinder.ingestion.discovery import add_company
from jobfinder.ingestion.parallel import database_path, visit_parallel


class ParallelVisitTests(unittest.TestCase):
    def test_visits_run_together_and_one_failure_does_not_stop_the_others(self):
        barrier = threading.Barrier(2, timeout=10)        # só passa se duas visitas estiverem abertas juntas

        class Client:
            def page(self, url):
                barrier.wait()
                if "quebra" in url:
                    raise RuntimeError("inesperado")
                return "<a href='/carreiras'>Trabalhe conosco</a>" if url.endswith(".br/") else "", url

        with tempfile.TemporaryDirectory() as folder:
            db = connect(str(Path(folder) / "j.sqlite3"))
            with db:
                add_company(db, "Boa", "https://boa.com.br", "TI", "https://x.com.br/")
                add_company(db, "Quebra", "https://quebra.com.br", "TI", "https://x.com.br/")
                run = db.execute("INSERT INTO discovery_runs(started_at) VALUES('x')").lastrowid
            rows = db.execute("SELECT * FROM companies ORDER BY domain").fetchall()
            barrier_rows = [rows[0], rows[1]]
            visits = visit_parallel(database_path(db), barrier_rows, run, 1, 2, Client)
            states = dict(db.execute("SELECT domain,state FROM companies").fetchall())
            db.close()
        self.assertEqual([v["state"] for v in visits], ["careers_found", "unreachable"])
        self.assertEqual(states, {"boa.com.br": "careers_found", "quebra.com.br": "unreachable"})


class ThrottleTests(unittest.TestCase):
    def test_rate_limited_ats_is_left_alone_and_company_retried_next_day(self):
        calls = []

        class Client:
            def get(self, url, headers=None):
                calls.append(url)
                raise HTTPError(url, 429 if "workable" in url else 404, "x", {}, None)
            page = get

        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        db.execute("CREATE TABLE companies(domain TEXT PRIMARY KEY,name TEXT)")
        ats.ensure_schema(db)
        db.executemany("INSERT INTO companies VALUES(?,?)", [("aaa.com", "Aaa"), ("zzz.com", "Zzz")])
        db.execute("INSERT INTO company_priority VALUES('aaa.com',3)")
        db.execute("INSERT INTO company_priority VALUES('zzz.com',1)")
        probed = ats.probe_batch(db, Client(), 2, clock=lambda: 10_000_000)
        self.assertEqual([p["domain"] for p in probed], ["zzz.com", "aaa.com"])
        self.assertEqual(sum("workable" in u for u in calls), 1)
        retry = db.execute("SELECT max(probed_at) FROM ats_probes").fetchone()[0]
        self.assertEqual(retry, 10_000_000 - ats.PROBE_INTERVAL + 86400)


if __name__ == "__main__":
    unittest.main()
