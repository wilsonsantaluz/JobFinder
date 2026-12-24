import sqlite3
import unittest
from unittest.mock import Mock
from urllib.error import HTTPError
from jobfinder.ingestion.catalog import connect, initialize, process, status, cycle, export_csv
from jobfinder.ingestion.directories import table_members, acate_links, profile_websites
from jobfinder.ingestion.queue import claim, finish, enqueue
from jobfinder.ingestion.discovery import run_discovery
from tempfile import TemporaryDirectory
from pathlib import Path

TABLE="""<table><tr><th>Associada</th><th>Site</th></tr>
<tr><td>Acme</td><td><a href="http://www.acme.com.br">www.acme.com.br</a></td></tr>
<tr><td>Another</td><td>www.another.com.br</td></tr>
<tr><td>Fake</td><td><a href="https://gupy.io/abc">Gupy</a></td></tr>
<tr><td>Error</td><td>www.invalid.com.b</td></tr>
</table><table><tr><th>Parceiro</th><th>Contato</th></tr><tr><td>Ad</td><td>www.ad.com</td></tr></table>"""
LISTING="""<a href="/associados/associado/?a=alpha">Acme</a>
<a href="/associados/associado/?a=alpha">Saiba Mais</a>
<a href="/associados/associado/?a=beta">Beta</a>
<a href="/associados/?lang=pt&pg=2">2</a>
<a href="https://unrelated.com/associados/?pg=3">3</a>"""
PROFILE='<a href="https://acme.com.br">Site</a><a href="https://linkedin.com/acme">Site</a><a href="https://ads.com">Parceiro</a>'
BA={"name":"BA","url":"https://directory.org/table","adapter":"member_table","sector":"TI"}
AC={"name":"ACATE","url":"https://www.acate.com.br/associados/","adapter":"acate_profiles","sector":"TI"}
class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.db=connect(":memory:")
    def tearDown(self):
        self.db.close()

    def test_table_members(self):
        self.assertEqual(list(table_members(TABLE,BA["url"])),[("Acme","https://www.acme.com.br/"),("Another","https://www.another.com.br/")])

    def test_leases_recovery_and_stale_worker(self):
        initialize(self.db,{"directories":[BA]})
        a=claim(self.db,100,10)
        self.assertIsNone(claim(self.db,101))
        b=claim(self.db,111)
        self.assertEqual(a["id"],b["id"])
        self.assertNotEqual(a["lease_token"],b["lease_token"])
        with self.assertRaises(RuntimeError):
            with self.db:
                finish(self.db,a,111,True,0,"stale")
        with self.db:
            finish(self.db,b,111,True,1,"ok",100)
        self.assertIsNone(claim(self.db,112))
        self.assertIsNotNone(claim(self.db,211))

    def test_acate_pagination_and_leads(self):
        client=Mock()
        initialize(self.db,{"directories":[AC]})
        t=claim(self.db,100)
        client.page.return_value=(LISTING,AC["url"])
        self.assertEqual(process(self.db,client,t,AC,lambda:100),0)
        self.assertEqual(status(self.db)["leads"],{"pending":2})
        self.assertEqual(self.db.execute("SELECT count(*) FROM catalog_tasks").fetchone()[0],4)
        t=claim(self.db,101)
        self.assertEqual(t["kind"],"acate_profile")
        client.page.return_value=(PROFILE,t["url"])
        self.assertEqual(process(self.db,client,t,AC,lambda:101),1)
        self.assertEqual(status(self.db)["companies"],1)
        t=claim(self.db,102)
        client.page.return_value=("<p>Site não informado</p>",t["url"])
        self.assertEqual(process(self.db,client,t,AC,lambda:102),0)
        self.assertEqual(status(self.db)["leads"],{"needs_review":1,"site_found":1})

    def test_table_refresh_and_dedupe(self):
        client=Mock()
        config={"directories":[BA]}
        initialize(self.db,config)
        client.page.return_value=(TABLE,BA["url"])
        self.assertEqual(process(self.db,client,claim(self.db,100),BA,lambda:100),2)
        self.assertEqual(initialize(self.db,config),0)
        self.assertIsNone(claim(self.db,101))
        self.assertEqual(process(self.db,client,claim(self.db,86500),BA,lambda:86500),0)
        self.assertEqual(status(self.db)["companies"],2)

    def test_rate_limit_retries_source(self):
        initialize(self.db,{"directories":[BA]})
        with self.db:
            enqueue(self.db,"BA","https://directory.org/page2","member_table")
        client=Mock()
        client.page.side_effect=HTTPError(BA["url"],429,"Too Many Requests",{"Retry-After":"7200"},None)
        t=claim(self.db,100)
        process(self.db,client,t,BA,lambda:100)
        self.assertIsNone(claim(self.db,7299))
        self.assertIsNotNone(claim(self.db,7300))
        self.assertEqual(self.db.execute("SELECT count(*) FROM catalog_events").fetchone()[0],1)

    def test_fails_empty_directory_instead_of_treating_as_success(self):
        initialize(self.db,{"directories":[BA]})
        client=Mock()
        client.page.return_value=("<p>Unavailable</p>",BA["url"])
        process(self.db,client,claim(self.db,100),BA,lambda:100)
        self.assertEqual(status(self.db)["queue"],{"retry":1})

    def test_visit_interval(self):
        config={"seeds":[dict(name="Acme",homepage="https://acme.com/",sector="ERP",evidence_url=BA["url"])]}
        client=Mock()
        client.page.return_value=("<p>Acme</p>","https://acme.com/")
        r=run_discovery(self.db,client,config,10,2,due_before="2000-01-01")
        self.assertEqual(r["visited"],1)
        r=run_discovery(self.db,client,config,10,2,due_before="2000-01-01")
        self.assertEqual(r["visited"],0)

    def test_export(self):
        config={"seeds":[dict(name="=danger",homepage="https://acme.com/",sector="ERP",evidence_url=BA["url"])]}
        initialize(self.db,config)
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"list.csv"
            export_csv(self.db,path)
            self.assertIn("'=danger",path.read_text(encoding="utf-8-sig"))

if __name__=="__main__":
    unittest.main()
