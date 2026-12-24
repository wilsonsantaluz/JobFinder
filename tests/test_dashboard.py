import json
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import urlopen
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
from contextlib import closing
from jobfinder.ingestion.catalog import connect, initialize
from jobfinder.ingestion.directories import heading_members
from jobfinder.web.dashboard import handler, readonly, render, metrics

class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/"db.sqlite3"
        self.db=connect(self.path)
        initialize(self.db,{"seeds":[dict(name='<script>bad</script>',homepage="https://example.com/",sector="ERP",evidence_url="https://directory.org/")]})

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_metrics_and_safe_render(self):
        with closing(readonly(self.path)) as db:
            self.assertEqual(metrics(db)["companies"],1)
            for route in ("/","/companies","/careers","/jobs","/queue"):
                result=render(db,route,{})
                self.assertIn("JobFinder",result)
            result=render(db,"/companies",{})
            self.assertNotIn("<script>bad</script>",result)
            self.assertIn("&lt;script&gt;",result)
            self.assertIn("example.com",result)

    def test_readonly_sqlite(self):
        with closing(readonly(self.path)) as db:
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM companies")

    def test_query_escaped(self):
        with closing(readonly(self.path)) as db:
            result=render(db,"/companies",{"q":["' OR 1=1 --"],"page":["nonsense"]})
            self.assertIn("0 registros",result)
            self.assertIn("Nenhum registro",result)

    def test_http(self):
        server=ThreadingHTTPServer(("127.0.0.1",0),handler(self.path))
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            base="http://127.0.0.1:"+str(server.server_port)
            with urlopen(base+"/health",timeout=5) as r:
                self.assertEqual(json.load(r)["status"],"ok")
                self.assertEqual(r.headers["X-Frame-Options"],"DENY")
            with urlopen(base+"/api/metrics",timeout=5) as r:
                self.assertEqual(json.load(r)["companies"],1)
            with urlopen(base+"/dashboard.css",timeout=5) as r:
                self.assertIn(b".metrics",r.read())
            with self.assertRaises(HTTPError) as exc:
                urlopen(base+"/unknown",timeout=5)
            self.assertEqual(exc.exception.code,404)
        finally:
            server.shutdown(); server.server_close(); thread.join()

    def test_industry_adapter(self):
        markup='<h4>Acme Energia</h4><a href="https://acme.com.br">Site do associado</a><h4>Sem site</h4><a href="https://ads.com">Patrocinador</a><h4>Proibido</h4><a href="https://gupy.io/acme">Site do associado</a><h2>Rodapé</h2><a href="https://irrelevant.com">Site do associado</a>'
        self.assertEqual(heading_members(markup,"https://directory.org/"),[("Acme Energia","https://acme.com.br/")])

if __name__=="__main__":
    unittest.main()
