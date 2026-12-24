import json
import sqlite3
import unittest
from urllib.error import HTTPError
from jobfinder.ingestion import ats

class Fake:
    """Cliente falso: mapeia URL -> texto ou exceção."""
    def __init__(self, routes):
        self.routes = routes
        self.calls = []
        self.headers = []
    def get(self, url, headers=None):
        self.calls.append(url)
        self.headers.append(headers)
        value = self.routes.get(url)
        if isinstance(value, Exception):
            raise value
        if value is None:
            raise HTTPError(url, 404, "nf", {}, None)
        return value, url
    page = get

def gh(*jobs):
    return json.dumps({"jobs": [{"id": i, "title": t, "absolute_url": f"https://job-boards.greenhouse.io/acme/jobs/{i}",
                                 "location": {"name": loc}} for i, t, loc in jobs]})

GH = "https://boards-api.greenhouse.io/v1/boards/acme/jobs"

def make_db():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript("CREATE TABLE companies(domain TEXT PRIMARY KEY,name TEXT,homepage TEXT,sector TEXT,discovered_at TEXT,last_checked TEXT,state TEXT);"
                     "CREATE TABLE career_sources(domain TEXT,url TEXT,adapter TEXT,board TEXT,evidence_url TEXT,first_seen TEXT,last_seen TEXT,state TEXT);")
    ats.ensure_schema(db)
    return db

def board(db, name="acme", kind="greenhouse"):
    ats.add_board(db, kind, name, "Acme", "acme.com")
    return db.execute("SELECT * FROM ats_boards WHERE ats=? AND board=?", (kind, name)).fetchone()

class ScanTests(unittest.TestCase):
    def setUp(self):
        self.db = make_db()

    def scan(self, routes, clock, kind="greenhouse", name="acme"):
        row = self.db.execute("SELECT * FROM ats_boards WHERE ats=? AND board=?", (kind, name)).fetchone()
        return ats.scan_board(self.db, Fake(routes), row, clock=lambda: clock)

    def status(self):
        return {r["ext_id"]: r["status"] for r in self.db.execute("SELECT * FROM postings")}

    def test_new_closed_reopened_and_only_tech(self):
        board(self.db)
        r = self.scan({GH: gh((1, "Backend Engineer", "São Paulo, SP"), (2, "Vendedor", "SP"))}, 1000)
        self.assertEqual((r["listed"], r["tech"], r["new"]), (2, 1, 1))
        self.assertEqual(self.status(), {"1": "open"})
        row = self.db.execute("SELECT * FROM postings").fetchone()
        self.assertEqual((row["country"], row["family"], row["baseline"]), ("BR", "backend", 1))
        # segunda leitura: vaga nova (não baseline) e a antiga some
        r = self.scan({GH: gh((3, "Data Engineer", "Remote - Brazil"))}, 2000)
        self.assertEqual((r["new"], r["closed"]), (1, 1))
        self.assertEqual(self.status(), {"1": "closed", "3": "open"})
        new = self.db.execute("SELECT * FROM postings WHERE ext_id='3'").fetchone()
        self.assertEqual((new["baseline"], new["remote"]), (0, "remote"))
        # a vaga volta
        r = self.scan({GH: gh((1, "Backend Engineer", "SP"), (3, "Data Engineer", "x"))}, 3000)
        self.assertEqual(r["reopened"], 1)
        self.assertEqual(self.status(), {"1": "open", "3": "open"})
        self.assertIsNone(self.db.execute("SELECT closed_at FROM postings WHERE ext_id='1'").fetchone()[0])

    def test_network_failure_never_closes(self):
        board(self.db)
        self.scan({GH: gh((1, "Backend Engineer", "SP"))}, 1000)
        for ex in (OSError("timeout"), HTTPError(GH, 500, "err", {}, None), ValueError("json ruim")):
            r = self.scan({GH: ex}, 2000)
            self.assertIn("error", r)
            self.assertEqual(self.status(), {"1": "open"})
        b = self.db.execute("SELECT * FROM ats_boards").fetchone()
        self.assertEqual((b["state"], b["fail_count"]), ("error", 3))
        self.assertGreater(b["next_due"], 2000)

    def test_empty_listing_needs_three_reads(self):
        board(self.db)
        self.scan({GH: gh((1, "Backend Engineer", "SP"))}, 1000)
        for i, expected in enumerate(("open", "open", "closed"), start=1):
            self.scan({GH: gh()}, 1000 + i)
            self.assertEqual(self.status(), {"1": expected})

    def test_gone_board_closes_after_second_404(self):
        board(self.db)
        self.scan({GH: gh((1, "Backend Engineer", "SP"))}, 1000)
        self.scan({}, 2000)
        self.assertEqual(self.status(), {"1": "open"})
        self.scan({}, 3000)
        self.assertEqual(self.status(), {"1": "closed"})
        self.assertEqual(self.db.execute("SELECT state FROM ats_boards").fetchone()[0], "gone")

    def test_http_url_is_rejected(self):
        board(self.db)
        payload = json.dumps({"jobs": [{"id": 1, "title": "Backend Engineer", "absolute_url": "http://x.com/1"}]})
        self.assertEqual(self.scan({GH: payload}, 1000)["tech"], 0)

class AdapterTests(unittest.TestCase):
    def test_lever(self):
        data = [{"id": "a", "text": "Senior Python Developer", "hostedUrl": "https://jobs.lever.co/x/a", "createdAt": 1700000000000,
                 "categories": {"location": "Remote - Brazil", "department": "Eng"}, "workplaceType": "remote",
                 "descriptionPlain": "We use AWS"}]
        raw = ats.fetch_lever(Fake({"https://api.lever.co/v0/postings/x?mode=json": json.dumps(data)}), "x")
        job = ats.tech_jobs(raw)[0]
        self.assertEqual((job["remote"], job["country"], job["seniority"], job["tags"]), ("remote", "BR", "senior", "python,aws"))
        self.assertAlmostEqual(job["posted"], 1700000000.0)

    def test_ashby_skips_unlisted(self):
        data = {"jobs": [{"id": "1", "title": "ML Engineer", "jobUrl": "https://jobs.ashbyhq.com/x/1", "location": "Remote",
                          "isRemote": True, "publishedAt": "2026-01-02T00:00:00.000+00:00"},
                         {"id": "2", "title": "ML Engineer 2", "jobUrl": "https://jobs.ashbyhq.com/x/2", "isListed": False}]}
        raw = ats.fetch_ashby(Fake({"https://api.ashbyhq.com/posting-api/job-board/x": json.dumps(data)}), "x")
        self.assertEqual([j["ext_id"] for j in raw], ["1"])
        self.assertEqual(ats.tech_jobs(raw)[0]["remote"], "remote")

    def test_smartrecruiters_paginates(self):
        def page(ids, total):
            return json.dumps({"totalFound": total, "content": [{"id": i, "name": "Software Engineer", "location": {"city": "Rio", "country": "br"}} for i in ids]})
        base = "https://api.smartrecruiters.com/v1/companies/x/postings?limit=100&offset="
        raw = ats.fetch_smartrecruiters(Fake({base + "0": page(["1", "2"], 3), base + "2": page(["3"], 3)}), "x")
        self.assertEqual([j["ext_id"] for j in raw], ["1", "2", "3"])

    def test_workable_and_recruitee(self):
        w = {"jobs": [{"title": "DevOps Engineer", "shortcode": "ABC", "city": "Lisboa", "country": "Portugal", "telecommuting": True}]}
        raw = ats.fetch_workable(Fake({"https://apply.workable.com/api/v1/widget/accounts/x?details=true": json.dumps(w)}), "x")
        self.assertEqual(raw[0]["url"], "https://apply.workable.com/x/j/ABC/")
        r = {"offers": [{"id": 9, "title": "Backend Developer", "careers_url": "https://x.recruitee.com/o/9", "status": "published", "location": "Recife, Brazil"},
                        {"id": 8, "title": "Draft", "careers_url": "https://x.recruitee.com/o/8", "status": "draft"}]}
        raw = ats.fetch_recruitee(Fake({"https://x.recruitee.com/api/offers/": json.dumps(r)}), "x")
        self.assertEqual([j["ext_id"] for j in raw], ["9"])
        with self.assertRaises(ValueError):
            ats.fetch_recruitee(Fake({}), "../evil")

    def test_inhire_resolves_tenant_and_reads_sibling_pages(self):
        api = "https://api.inhire.app"
        root = {"jobsPage": [{"jobId": "t1", "displayName": "Banco de Talentos", "status": "published"}],
                "otherCareerPages": [{"careerPage": "qore", "name": "Qore"}, {"careerPage": "../evil"}]}
        qore = {"tenantName": "Qore", "jobsPage": [{"jobId": "j1", "displayName": "Engenheiro de Software Sênior", "status": "published", "workplaceType": "Hybrid",
                              "location": "São Paulo, SP, BR"}, {"jobId": "j2", "displayName": "Rascunho", "status": "draft"},
                             {"jobId": "j1", "displayName": "Duplicada", "status": "published"}]}
        fake = Fake({api + "/tenants/public/config/resolve/integra": json.dumps({"tenant": {"id": "banni"}}),
                     api + "/job-posts/public/pages": json.dumps(root),
                     api + "/job-posts/public/pages/careerPage/qore": json.dumps(qore)})
        raw = ats.fetch_inhire(fake, "integra")
        self.assertEqual([(j["ext_id"], j["url"]) for j in raw], [("j1", "https://integra.inhire.app/qore/vagas/j1")])
        job = ats.tech_jobs(raw)[0]
        self.assertEqual((job["remote"], job["country"], job["company"]), ("hybrid", "BR", "Qore"))
        self.assertEqual([h for h in fake.headers if h], [{"x-tenant": "banni"}] * 2)       # tenant resolvido, não o rótulo do host
        self.assertFalse([u for u in fake.calls if "evil" in u])

    def test_inhire_partial_reads_and_unknown_tenants_fail(self):
        api = "https://api.inhire.app"
        base = {api + "/tenants/public/config/resolve/x": json.dumps({"tenant": {"id": "x"}}),
                api + "/job-posts/public/pages": json.dumps({"jobsPage": [], "otherCareerPages": [{"careerPage": "irma"}]})}
        with self.assertRaises(HTTPError):                       # página-irmã fora do ar: nada de leitura parcial
            ats.fetch_inhire(Fake(base), "x")
        with self.assertRaises(ValueError):
            ats.fetch_inhire(Fake({api + "/tenants/public/config/resolve/x": json.dumps({"tenant": {}})}), "x")
        with self.assertRaises(ValueError):
            ats.fetch_inhire(Fake({}), "../evil")

    def test_group_board_stores_each_companys_own_name(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        ats.ensure_schema(db)
        ats.add_board(db, "inhire", "banni", "Banni")
        api = "https://api.inhire.app"
        page = {"tenantName": "Conveste", "jobsPage": [{"jobId": "c1", "displayName": "Desenvolvedor Sênior", "status": "published",
                                                      "workplaceType": "On-site", "location": "Goiânia, GO, BR"}]}
        fake = Fake({api + "/tenants/public/config/resolve/banni": json.dumps({"tenant": {"id": "banni"}}),
                     api + "/job-posts/public/pages": json.dumps({"tenantName": "Banni", "jobsPage": [], "otherCareerPages": [{"careerPage": "conveste"}]}),
                     api + "/job-posts/public/pages/careerPage/conveste": json.dumps(page)})
        ats.scan_board(db, fake, db.execute("SELECT * FROM ats_boards").fetchone())
        row = db.execute("SELECT company,uf,city,search FROM postings").fetchone()
        self.assertEqual((row["company"], row["uf"], row["city"]), ("Conveste", "GO", "Goiânia"))
        self.assertIn("conveste", row["search"])
        db.close()

    def test_solides_paginates_and_keeps_only_open_visible_jobs(self):
        def job(i, state="em_andamento", hidden=False, **kw):
            return {"id": i, "title": f"Vaga {i}", "currentState": state, "isHiddenJob": hidden, "jobType": "presencial", "homeOffice": False,
                    "city": {"name": "Belo Horizonte"}, "state": {"code": "MG"}, "address": {"country": {"name": "Brasil", "code": "BR"}}, **kw}
        base = "https://apigw.solides.com.br/jobs/v3/home/vacancy?slug=acme&page=%d&take=50"
        body = lambda items, total: json.dumps({"success": True, "data": {"totalPages": total, "data": items}})
        fake = Fake({base % 1: body([job(1, title="Desenvolvedor Backend Pleno"), job(2, "encerrada"), job(3, hidden=True)], 2),
                     base % 2: body([job(4, title="Engenheiro de Dados", homeOffice=True)], 2)})
        raw = ats.fetch_solides(fake, "acme")
        self.assertEqual([(j["ext_id"], j["url"]) for j in raw], [("1", "https://acme.vagas.solides.com.br/vaga/1"), ("4", "https://acme.vagas.solides.com.br/vaga/4")])
        self.assertEqual(ats.tech_jobs(raw)[1]["remote"], "remote")
        with self.assertRaises(ValueError):
            ats.fetch_solides(Fake({base % 1: json.dumps({"data": {}})}), "acme")
        with self.assertRaises(ValueError):
            ats.fetch_solides(Fake({}), "a/b")

    def test_gupy_embedded_data(self):
        jobs = [{"id": 1, "title": "Desenvolvedor Java Pleno", "type": "vacancy_type_effective",
                 "workplace": {"address": {"country": "Brasil", "stateShortName": "SP", "city": "Campinas"}, "workplaceType": "hybrid"}},
                {"id": 2, "title": "Banco de Talentos", "type": "vacancy_type_talent_pool"}]
        markup = '<html><script id="__NEXT_DATA__" type="application/json">' + json.dumps({"props": {"pageProps": {"jobs": jobs}}}) + "</script></html>"
        raw = ats.fetch_gupy(Fake({"https://acme.gupy.io/": markup}), "acme")
        self.assertEqual(len(raw), 1)
        job = ats.tech_jobs(raw)[0]
        self.assertEqual((job["url"], job["remote"], job["country"], job["seniority"]), ("https://acme.gupy.io/jobs/1", "hybrid", "BR", "mid"))
        with self.assertRaises(ValueError):
            ats.fetch_gupy(Fake({"https://acme.gupy.io/": "<html></html>"}), "acme")

class DiscoveryTests(unittest.TestCase):
    def test_slug_candidates(self):
        self.assertEqual(ats.slug_candidates("Conta Azul", "contaazul.com"), ["contaazul", "conta-azul"])

    def test_probe_requires_identity(self):
        db = make_db()
        match = {"domain": "acme.com", "name": "Acme"}
        good = Fake({GH: gh((1, "Backend Engineer", "SP"))})
        self.assertEqual(ats.probe_company(db, good, match), [("greenhouse", "acme")])
        # slug igual ao nome mas domínio diferente e URLs de outra empresa: rejeitado
        db2 = make_db()
        other = {"domain": "acmecorp.com", "name": "Acme"}
        self.assertEqual(ats.probe_company(db2, Fake({GH: gh((1, "Backend Engineer", "SP"))}), other), [])
        self.assertEqual(db2.execute("SELECT count(*) FROM ats_boards").fetchone()[0], 0)

    def test_register_from_career_sources_and_sync(self):
        db = make_db()
        db.execute("INSERT INTO companies VALUES('acme.com','Acme','https://acme.com','TI','x',NULL,'pending')")
        db.execute("INSERT INTO career_sources VALUES('acme.com','https://jobs.lever.co/acme','lever','acme','x','x','x','discovered')")
        client = Fake({"https://api.lever.co/v0/postings/acme?mode=json": json.dumps([{"id": "1", "text": "Software Engineer", "hostedUrl": "https://jobs.lever.co/acme/1"}])})
        out = ats.sync(db, client, scan_limit=5, probe_limit=0, clock=lambda: 5000)
        self.assertEqual((out["registered"], out["scans"], out["new"], out["open_postings"]), (1, 1, 1, 1))
        # ainda não venceu o intervalo: não relê
        out = ats.sync(db, client, scan_limit=5, probe_limit=0, clock=lambda: 5100)
        self.assertEqual(out["scans"], 0)
        out = ats.sync(db, client, scan_limit=5, probe_limit=0, clock=lambda: 5000 + ats.SCAN_INTERVAL + 1)
        self.assertEqual(out["scans"], 1)

if __name__ == "__main__":
    unittest.main()

class CycleIntegration(unittest.TestCase):
    def test_cycle_syncs_postings_with_seeds(self):
        import tempfile
        from pathlib import Path
        from jobfinder.ingestion import catalog as cs
        with tempfile.TemporaryDirectory() as d:
            seeds = Path(d) / "seeds.json"
            seeds.write_text(json.dumps({"boards": [{"ats": "greenhouse", "board": "acme", "company": "Acme"}]}), encoding="utf-8")
            db = cs.connect(":memory:")
            result = cs.cycle(db, Fake({}), {"seeds": [], "directories": []}, 5, 0, 3, 48, boards=5, probes=0,
                              seeds=str(seeds), ats_client=Fake({GH: gh((1, "Backend Engineer", "SP"))}))
            self.assertEqual((result["vagas"]["new"], result["vagas"]["open_postings"]), (1, 1))
            self.assertEqual(result["postings"], {"open": 1})
            self.assertEqual(result["ats_boards"], {"active": 1})
            # sem boards/probes: nada é sincronizado (compatível com o comportamento anterior)
            self.assertIsNone(cs.cycle(db, Fake({}), {"seeds": [], "directories": []}, 5, 0, 3, 48)["vagas"])

class MigrationTests(unittest.TestCase):
    def test_old_postings_table_gets_place_columns(self):
        db = sqlite3.connect(":memory:")
        db.execute("""CREATE TABLE postings (id INTEGER PRIMARY KEY, ats TEXT, board TEXT, ext_id TEXT, company TEXT, domain TEXT, title TEXT,
            location TEXT, country TEXT, remote TEXT, url TEXT, department TEXT, description TEXT, family TEXT, seniority TEXT, tags TEXT,
            posted_at REAL, first_seen REAL, last_seen REAL, closed_at REAL, status TEXT, baseline INTEGER, search TEXT)""")
        db.execute("INSERT INTO postings(id,ats,board,ext_id,company,title,location,country,url) VALUES(1,'g','b','1','C','T','Campinas, São Paulo, Brasil','BR','https://x')")
        db.execute("INSERT INTO postings(id,ats,board,ext_id,company,title,location,country,url) VALUES(2,'g','b','2','C','T','Remote','','https://x')")
        ats.ensure_schema(db)
        ats.ensure_schema(db)                                   # idempotente
        self.assertEqual(db.execute("SELECT city,city_key,uf FROM postings WHERE id=1").fetchone(), ("Campinas", "campinas", "SP"))
        self.assertEqual(db.execute("SELECT city,uf FROM postings WHERE id=2").fetchone(), ("", ""))
