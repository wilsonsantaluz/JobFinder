import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from fastapi.testclient import TestClient

from jobfinder.api.dashboard import create_dashboard_app, metrics
from jobfinder.infra.db import readonly
from jobfinder.ingestion.catalog import connect, initialize
from jobfinder.ingestion.directories import heading_members


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "db.sqlite3"
        self.db = connect(self.path)
        initialize(
            self.db,
            {"seeds": [dict(name="<script>bad</script>", homepage="https://example.com/", sector="ERP", evidence_url="https://directory.org/")]},
        )
        self.client = TestClient(create_dashboard_app(self.path))

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_metrics_and_overview(self):
        with closing(readonly(self.path)) as db:
            self.assertEqual(metrics(db)["companies"], 1)
        res = self.client.get("/api/metrics")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["companies"], 1)
        self.assertEqual(res.headers.get("Cache-Control"), "no-store")
        ov = self.client.get("/api/v1/dashboard/overview")
        self.assertEqual(ov.status_code, 200)
        self.assertIn("cycles", ov.json())
        self.assertIn("labels", ov.json())

    def test_ai_overview_endpoint_works_before_and_after_the_nightly_job_runs(self):
        body = self.client.get("/api/v1/dashboard/ai").json()
        self.assertEqual((body["ai"]["calls"], body["ai"]["budget"], body["render"]["rendered"]), (0, None, 0))
        self.assertEqual(body["growth"]["new_boards_24h"], [])
        from jobfinder.infra.llm_ledger import LlmLedger
        from jobfinder.ingestion.rendering import ensure_schema_render
        ensure_schema_render(self.db)
        ledger = LlmLedger(self.db)
        ledger.set_budget(400)
        ledger.record("deepseek", 1000, 50)
        self.db.execute("INSERT INTO render_state(domain,last_rendered,status,jobs,boards,via) VALUES('a.com',1,'ok',2,0,'llm')")
        self.db.commit()
        body = self.client.get("/api/v1/dashboard/ai").json()
        self.assertEqual((body["ai"]["calls"], body["ai"]["remaining"], body["ai"]["tokens_in"]), (1, 399, 1000))
        self.assertEqual((body["render"]["rendered"], body["render"]["with_jobs"], body["render"]["by_via"][0]["via"]), (1, 1, "llm"))

    def test_growth_ignores_first_read_baseline_and_ranks_new_boards(self):
        import time
        from jobfinder.ingestion.ats import ensure_schema
        ensure_schema(self.db)
        now = time.time()
        self.db.execute("INSERT INTO ats_boards(ats,board,company,domain,source,state,added_at,next_due,open_count) VALUES('greenhouse','acme','Acme','acme.com','seed','active',?,?,2)", (now, now))
        for ext, baseline, country in (("1", 1, "BR"), ("2", 0, "BR"), ("3", 0, "US")):
            self.db.execute("""INSERT INTO postings(ats,board,ext_id,company,domain,title,location,country,remote,url,department,description,family,seniority,tags,
                first_seen,last_seen,status,baseline,search,city,city_key,uf) VALUES('greenhouse','acme',?,'Acme','acme.com','Dev','','',?,'https://acme.com/'||?,'','','backend','','',?,?,'open',?,'','','','')""",
                       (ext, "", ext, now, now, baseline))
            self.db.execute("UPDATE postings SET country=? WHERE ext_id=?", (country, ext))
        self.db.commit()
        g = self.client.get("/api/v1/dashboard/ai").json()["growth"]
        self.assertEqual([(r["ats"], r["total"], r["br"]) for r in g["new_postings_24h"]], [("greenhouse", 2, 1)])
        self.assertEqual([(b["board"], b["open_total"], b["open_br"]) for b in g["top_new_boards_24h"]], [("acme", 2, 2)])

    def test_resource_endpoints_and_sqli_safety(self):
        for route in ("companies", "careers", "jobs", "boards", "queue"):
            res = self.client.get(f"/api/v1/dashboard/{route}")
            self.assertEqual(res.status_code, 200, route)
            body = res.json()
            self.assertIn("items", body)
            self.assertIn("total", body)
        res = self.client.get("/api/v1/dashboard/companies", params={"q": "' OR 1=1--"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["total"], 0)
        self.assertEqual(self.client.get("/api/v1/dashboard/companies").json()["items"][0]["name"], "<script>bad</script>")

    def test_readonly_sqlite(self):
        with closing(readonly(self.path)) as db:
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM companies")

    def test_industry_adapter(self):
        markup = '<h4>Alpha Indústria</h4><a href="https://www.alpha.ind.br/">Site do Associado</a>'
        self.assertEqual(heading_members(markup, "https://www.abraman.org.br/associados/"), [("Alpha Indústria", "https://www.alpha.ind.br/")])

    def test_http_health_and_spa(self):
        health = self.client.get("/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json()["status"], "ok")
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/unknown").status_code, 404)
        self.assertEqual(self.client.get("/api/unknown").status_code, 404)
        self.assertIn("X-Frame-Options", health.headers)


if __name__ == "__main__":
    unittest.main()
