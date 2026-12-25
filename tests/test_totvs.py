import sqlite3
import unittest

from jobfinder.ingestion import ats
from jobfinder.ingestion.ats import totvs
from jobfinder.ingestion.discovery import adapter_for

BOARD = "https://atracaodetalentos.totvs.app/acme"


def item(code, title, hide="False"):
    return (f'<div class="index__job-opportunities__grid__item" data-code="{code}" data-title="{title}" '
            f'data-city-name="Eun&#xE1;polis" data-state-small-name="BA" data-department-name="TI" data-hide-location="{hide}">'
            f'<div><a class="x" href="{BOARD}/{code}/vaga" data-cy="job-opportunity-link">{title}</a></div></div>')


def page(*items):
    return ('<script>window.divulgationName = "GRUPO ACME";</script><div id="listJobOpportunities">'
            + "".join(items) + "</div>")


class Fake:
    def __init__(self, markup, final=BOARD + "/extended"):
        self.markup, self.final = markup, final

    def page(self, url):
        return self.markup, self.final


class TotvsTests(unittest.TestCase):
    def test_reads_jobs_skipping_talent_pool(self):
        markup = page(item(1, "Desenvolvedor Java"), item(2, "Analista de Dados", hide="True"), item(3, "Banco de Talentos - TI"))
        jobs = ats.ADAPTERS["totvs"](Fake(markup), "acme")
        self.assertEqual([j["title"] for j in jobs], ["Desenvolvedor Java", "Analista de Dados"])
        self.assertEqual(jobs[0]["location"], "Eunápolis, BA, BR")
        self.assertEqual(jobs[1]["location"], "Remoto")
        self.assertEqual((jobs[0]["company"], jobs[0]["url"]), ("GRUPO ACME", BOARD + "/1/vaga"))

    def test_missing_company_or_changed_layout_never_closes_jobs(self):
        for client in (Fake("<html></html>", "https://atracaodetalentos.totvs.app/?status=404"),
                       Fake(page().replace("listJobOpportunities", "outra")),
                       Fake(page(item(1, "Dev").replace("data-cy", "data-x")))):
            with self.assertRaises(ValueError):
                ats.ADAPTERS["totvs"](client, "acme")
        self.assertEqual(ats.ADAPTERS["totvs"](Fake(page()), "acme"), [])

    def test_recognizes_company_links(self):
        self.assertEqual(adapter_for(BOARD + "/1/vaga"), ("totvs", "acme"))
        self.assertEqual(adapter_for("https://atracaodetalentos.totvs.app/portal")[0], "unsupported_ats")

    def test_portal_registers_boards(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        ats.ensure_schema(db)
        markup = f'<a b-x class="company-link"\n href="{BOARD}?source=portal&amp;a=1" target="_blank">GRUPO ACME</a>'
        client = Fake(markup, totvs.PORTAL_URL)
        self.assertEqual(ats.discover_portal(db, client, clock=lambda: 1000), 1)
        self.assertEqual(ats.discover_portal(db, client, clock=lambda: 2000), 0)
        self.assertEqual(db.execute("SELECT ats,board,company FROM ats_boards").fetchone()[:], ("totvs", "acme", "GRUPO ACME"))


if __name__ == "__main__":
    unittest.main()
