import json
import sqlite3
import unittest
from unittest.mock import Mock
from jobfinder.infra.http_client import safe_url
from jobfinder.ingestion.directories import member_links
from jobfinder.ingestion.discovery import (
 SCHEMA_KB, add_company, career_links, run_discovery, adapter_for
)

DIRECTORY = """<a href="https://www.acme.com.br/" aria-label="Acessar o site de Acme (abre em nova aba)">Site</a>
<a href="https://www.linkedin.com/acme" aria-label="Visit the Acme website (opens in a new tab)">Social</a>
<a href="https://portal.gupy.io/acme" aria-label="Acessar o site de Acme">Vagas</a>
<a href="https://other.com/">Sem evidência de associado</a>"""
HOME = """<a href="/trabalhe-conosco">Trabalhe conosco</a>
<a href="https://jobs.quickin.io/acme">Carreiras</a>
<a href="https://acme.gupy.io/">Vagas</a>
<a href="https://unrelated.com/careers">Carreiras de terceiro</a>"""
FORM = '<form><input name="email"><input name="resume"><button type="submit">Enviar</button></form>'

class Tests(unittest.TestCase):
 def test_directory_uses_label_and_excludes_aggregators(self):
    self.assertEqual(list(member_links(DIRECTORY,"https://directory.org/")),[("Acme","https://www.acme.com.br/")])

 def test_english_member_label(self):
    self.assertEqual(list(member_links('<a href="https://acme.com" aria-label="Visit the Acme website (opens in a new tab)">Site</a>',"https://directory.org")), [("Acme","https://acme.com/")])

 def test_official_career_links(self):
    self.assertEqual(set(career_links(HOME,"https://acme.com.br/","acme.com.br")),{"https://acme.com.br/trabalhe-conosco","https://jobs.quickin.io/acme","https://acme.gupy.io/"})

 def test_safe_urls(self):
    for url in ("http://acme.com","https://127.0.0.1","https://localhost","https://acme.com:8080","https://test.local"):
        with self.assertRaises(ValueError):
            safe_url(url)

 def test_sqlite_dedupe_and_observation_history(self):
    db=sqlite3.connect(":memory:")
    client=Mock()
    config={"seeds":[{"name":"Acme","homepage":"https://www.acme.com.br/","sector":"ERP","evidence_url":"https://directory.org/"}],
            "directories":[{"url":"https://directory.org/","sector":"ERP","adapter":"member_links"}]}
    def page(url):
        if url=="https://directory.org/":
            return DIRECTORY,url
        if url=="https://www.acme.com.br/":
            return HOME,url
        if "trabalhe-conosco" in url:
            return '<a href="/jobs/1">Software Engineer</a>',url
        j={"@type":"JobPosting","title":"Software Engineer","hiringOrganization":{"name":"Acme"},"jobLocationType":"TELECOMMUTE","validThrough":"2099-01-01"}
        return '<script type="application/ld+json">'+json.dumps(j)+'</script>'+FORM,url
    client.page.side_effect=page
    r=run_discovery(db,client,config,30,6)
    self.assertEqual(r["total_companies"],1)
    self.assertEqual(r["new_companies"],1)
    self.assertEqual(r["native_jobs"][0]["state"],"confirmed")
    self.assertEqual(db.execute("SELECT count(*) FROM career_sources WHERE adapter='unsupported_ats'").fetchone()[0],1)
    r2=run_discovery(db,client,config,30,6)
    self.assertEqual(r2["new_companies"],0)
    self.assertEqual(db.execute("SELECT count(*) FROM discovery_runs").fetchone()[0],2)
    self.assertEqual(db.execute("SELECT count(*) FROM native_jobs").fetchone()[0],1)

 def test_closed_metadata_and_wrong_org(self):
    for org,expires,want in [("Acme","2000-01-01","closed"),("Other","2099-01-01","uncertain")]:
        db=sqlite3.connect(":memory:")
        client=Mock()
        j={"@type":"JobPosting","title":"Software Engineer","hiringOrganization":{"name":org},"validThrough":expires}
        client.page.return_value=('<script type="application/ld+json">'+json.dumps(j)+'</script>'+FORM,"https://acme.com/")
        config={"seeds":[dict(name="Acme",homepage="https://acme.com/",sector="ERP",evidence_url="https://directory.org/")]}
        r=run_discovery(db,client,config,1,1)
        self.assertEqual(r["native_jobs"][0]["state"],want)

 def test_board_detection(self):
    self.assertEqual(adapter_for("https://job-boards.greenhouse.io/acme/jobs/123"),("greenhouse","acme"))
    self.assertEqual(adapter_for("https://integra.inhire.app/conveste/vagas"),("inhire","integra"))
    self.assertEqual(adapter_for("https://solides.vagas.solides.com.br/vaga/955195"),("solides","solides"))
    self.assertEqual(adapter_for("https://vagas.solides.com.br/vagas/todas"),("native",None))   # portal geral, não é uma empresa
    self.assertEqual(adapter_for("https://api.inhire.app/x"),("unsupported_ats",None))

if __name__=="__main__":
    unittest.main()
