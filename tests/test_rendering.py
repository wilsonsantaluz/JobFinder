import sqlite3
import time
import unittest
from jobfinder.domain.models import RenderedPage
from jobfinder.infra.llm import BudgetExceeded, LlmError
from jobfinder.ingestion import ats, rendering

NOW = 1_800_000_000.0
HOME = "https://acme.com.br"


def make_db():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    rendering.ensure_schema_render(db)
    return db


def add_company(db, domain="acme.com.br", state="careers_found", name="Acme"):
    db.execute("INSERT INTO companies(domain,name,homepage,sector,discovered_at,state) VALUES(?,?,?,?,?,?)", (domain, name, f"https://{domain}", "tec", "2026-01-01", state))
    return domain


def career_page(links, text="Vagas: Engenheiro de Software Sênior, Analista de RH, Desenvolvedor Backend Pleno", url=HOME + "/carreiras"):
    return RenderedPage(url, "<html><body>" + "".join(f'<a href="{h}">{t}</a>' for h, t in links) + "</body></html>", text, tuple(links))


class FakeClient:
    def __init__(self, blocked=()):
        self.blocked, self.checked = set(blocked), []
    def can_fetch(self, url):
        self.checked.append(url)
        return url not in self.blocked


class FakeRenderer:
    def __init__(self, pages):
        self.pages, self.rendered = pages, []
    def render(self, url):
        self.rendered.append(url)
        value = self.pages.get(url)
        if isinstance(value, Exception):
            raise value
        if value is None:
            raise OSError("falha do navegador")
        return value


class FakeLlm:
    def __init__(self, answer=None, error=None):
        self.answer, self.error, self.calls = answer or {"jobs": []}, error, 0
    def chat_json(self, system, user, *, max_tokens=1200, cache_key=None):
        self.calls += 1
        if self.error:
            raise self.error
        return self.answer


LISTING = [(HOME + "/vagas/1", "Engenheiro de Software Sênior"), (HOME + "/vagas/2", "Analista de RH"), (HOME + "/vagas/3", "Desenvolvedor Backend Pleno")]
GOOD = {"jobs": [{"link": 0, "title": "Engenheiro de Software Sênior", "location": "São Paulo, SP"},
                 {"link": 1, "title": "Analista de RH"}, {"link": 2, "title": "Desenvolvedor Backend Pleno", "location": "Remoto"}]}


def run(db, renderer, llm=None, client=None, clock=lambda: NOW, **kw):
    return rendering.run_render(db, client or FakeClient(), renderer, llm, clock=clock, **kw)


class RenderTests(unittest.TestCase):
    def setUp(self):
        self.db = make_db()
        add_company(self.db)

    def postings(self):
        return [dict(r) for r in self.db.execute("SELECT * FROM postings WHERE ats='rendered' ORDER BY title")]

    def test_llm_jobs_become_postings_filtered_to_tech_and_marked_rendered(self):
        report = run(self.db, FakeRenderer({HOME: career_page(LISTING)}), FakeLlm(GOOD))
        self.assertEqual((report["companies"], report["via"]["llm"]), (1, 1))
        rows = self.postings()
        self.assertEqual([r["title"] for r in rows], ["Desenvolvedor Backend Pleno", "Engenheiro de Software Sênior"])    # "Analista de RH" não é tecnologia
        self.assertEqual({r["board"] for r in rows}, {"acme.com.br"})
        self.assertEqual(rows[1]["uf"], "SP")
        self.assertTrue(all(r["status"] == "open" and r["baseline"] == 1 for r in rows))
        state = self.db.execute("SELECT * FROM render_state").fetchone()
        self.assertEqual((state["status"], state["via"]), ("ok", "llm"))

    def test_ats_link_on_rendered_page_registers_board_without_calling_llm(self):
        links = [("https://jobs.lever.co/acme", "Vagas"), (HOME + "/sobre", "Sobre")]
        llm = FakeLlm(GOOD)
        report = run(self.db, FakeRenderer({HOME: career_page(links)}), llm)
        self.assertEqual((llm.calls, report["via"]["ats-link"], report["new_boards_registered"]), (0, 1, 1))
        self.assertIsNotNone(self.db.execute("SELECT 1 FROM ats_boards WHERE ats='lever' AND board='acme'").fetchone())
        self.assertEqual(self.postings(), [])

    def test_redirect_to_supported_ats_is_recorded(self):
        redirected = RenderedPage("https://acme.gupy.io/", "<html></html>", "vagas", ())
        report = run(self.db, FakeRenderer({HOME: redirected}), FakeLlm(GOOD))
        self.assertEqual(report["new_boards_registered"], 1)
        self.assertIsNotNone(self.db.execute("SELECT 1 FROM ats_boards WHERE ats='gupy' AND board='acme'").fetchone())

    def test_counts_separate_extracted_from_tech_jobs(self):
        report = run(self.db, FakeRenderer({HOME: career_page(LISTING)}), FakeLlm(GOOD))
        self.assertEqual((report["jobs_extracted"], report["tech_jobs"]), (3, 2))
        self.assertEqual(self.db.execute("SELECT jobs FROM render_state").fetchone()[0], 2)
        self.assertEqual(len(self.postings()), 2)

    def test_foreign_domain_page_is_rejected(self):
        foreign = RenderedPage("https://outro.com/carreiras", "<html></html>", "x", ())
        report = run(self.db, FakeRenderer({HOME: foreign}), FakeLlm(GOOD))
        self.assertEqual((report["errors"], report["jobs_extracted"]), (1, 0))

    def test_robots_disallow_is_respected(self):
        renderer = FakeRenderer({HOME: career_page(LISTING)})
        report = run(self.db, renderer, FakeLlm(GOOD), client=FakeClient(blocked=[HOME]))
        self.assertEqual((renderer.rendered, report["errors"]), ([], 1))
        self.assertIn("robots.txt", self.db.execute("SELECT error FROM render_state").fetchone()[0])

    def test_llm_failures_do_not_crash_and_are_reported(self):
        for exc in (LlmError("HTTP 500"), BudgetExceeded("teto")):
            db = make_db(); add_company(db)
            report = run(db, FakeRenderer({HOME: career_page(LISTING)}), FakeLlm(error=exc))
            self.assertEqual((report["companies"], report["jobs_extracted"]), (1, 0))
            self.assertTrue(report["llm_errors"])

    def test_without_llm_only_deterministic_layers_run(self):
        report = run(self.db, FakeRenderer({HOME: career_page(LISTING)}), None)
        self.assertEqual((report["jobs_extracted"], self.postings()), (0, []))

    def test_missing_jobs_are_not_closed_immediately_but_expire_with_visibility_window(self):
        run(self.db, FakeRenderer({HOME: career_page(LISTING)}), FakeLlm(GOOD))
        # noite seguinte: o extrator listou só uma vaga; a outra NÃO é encerrada na hora
        self.db.execute("UPDATE render_state SET last_rendered=?", (NOW - 8 * 86400,))
        later = NOW + 86400
        run(self.db, FakeRenderer({HOME: career_page(LISTING)}), FakeLlm({"jobs": [GOOD["jobs"][0]]}), clock=lambda: later)
        self.assertEqual([r["status"] for r in self.postings()], ["open", "open"])
        # só depois da janela de 3 dias sem ser vista é que a vaga é encerrada
        far = later + 4 * 86400
        self.db.execute("UPDATE render_state SET last_rendered=?", (later - 8 * 86400,))
        run(self.db, FakeRenderer({HOME: career_page(LISTING)}), FakeLlm({"jobs": [GOOD["jobs"][0]]}), clock=lambda: far)
        self.assertEqual(sorted(r["status"] for r in self.postings()), ["closed", "open"])

    def test_normal_sync_never_scans_rendered_boards(self):
        run(self.db, FakeRenderer({HOME: career_page(LISTING)}), FakeLlm(GOOD))
        calls = []
        class Spy:
            def get(self, url):
                calls.append(url)
                raise OSError("não deveria ser chamado para 'rendered'")
            page = json = get
        report = ats.sync(self.db, Spy(), scan_limit=50, probe_limit=0, clock=lambda: NOW + 10 ** 9)
        self.assertEqual((report["scans"], calls), (0, []))


class PickTests(unittest.TestCase):
    def test_selection_rules(self):
        db = make_db()
        for d in ("novo.com", "comats.com", "recente.com", "vencida.com", "pendente.com", "vazia-velha.com"):
            add_company(db, d, "pending" if d == "pendente.com" else "careers_found")
        ats.add_board(db, "greenhouse", "comats", "ComAts", "comats.com")
        db.execute("INSERT INTO render_state VALUES('recente.com',?, 'ok', 5, 0, 'llm', NULL)", (NOW - 86400,))
        db.execute("INSERT INTO render_state VALUES('vencida.com',?, 'ok', 5, 0, 'llm', NULL)", (NOW - 8 * 86400,))
        db.execute("INSERT INTO render_state VALUES('vazia-velha.com',?, 'ok', 0, 0, '', NULL)", (NOW - 15 * 86400,))
        got = [r["domain"] for r in rendering.pick_companies(db, NOW, 50)]
        self.assertEqual(got[0], "novo.com")                                  # nunca renderizadas primeiro
        self.assertCountEqual(got, ["novo.com", "vencida.com", "vazia-velha.com"])
        self.assertEqual(len(rendering.pick_companies(db, NOW, 1)), 1)        # respeita o limite
        status = rendering.render_status(db)
        self.assertEqual(status["empresas_renderizadas"], 3)


if __name__ == "__main__":
    unittest.main()
