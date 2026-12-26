import csv
import io
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path

from jobfinder.cli.catalog import pause_after
from jobfinder.ingestion import cnpj
from jobfinder.ingestion.discovery import SCHEMA_KB, pick_visits


def establishment(base, email, cnae="6201501", uf="BA", status="02", trade="", branch="1"):
    row = [""] * 30
    row[0], row[3], row[4], row[5], row[11], row[19], row[20], row[27] = base, branch, trade, status, cnae, uf, "3849", email
    return row


def archive(folder, name, lines):
    text = io.StringIO()
    csv.writer(text, delimiter=";", quoting=csv.QUOTE_ALL).writerows(lines)
    path = Path(folder) / name
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(name.replace(".zip", ".CSV"), text.getvalue().encode("latin-1"))
    return path


class CnpjTests(unittest.TestCase):
    def test_email_domain_rejects_free_accountant_and_invalid(self):
        self.assertEqual(cnpj.email_domain("RH@WWW.Acme.com.br"), "acme.com.br")
        for email in ("x@gmail.com", "x@abccontabilidade.com.br", "sem-arroba", "x@localhost", "x@a b.com", ""):
            self.assertEqual(cnpj.email_domain(email), "", email)

    def test_collects_only_active_tech_of_the_state_with_exclusive_domain(self):
        lines = [establishment("001", "a@acme.com.br", trade="ACME"),
                 establishment("002", "a@gmail.com"),
                 establishment("003", "a@fora.com.br", uf="SP"),
                 establishment("004", "a@baixada.com.br", status="08"),
                 establishment("005", "a@padaria.com.br", cnae="4721102"),
                 establishment("006", "a@compartilhado.com.br")]
        lines += [establishment(f"9{i}", "a@compartilhado.com.br", cnae="4721102") for i in range(4)]
        with tempfile.TemporaryDirectory() as folder:
            collector = cnpj.Collector("ba")
            path = archive(folder, "Estabelecimentos0.zip", lines)
            collector.feed(cnpj.rows(path))
            collector.count(cnpj.rows(path))
            national = cnpj.Collector("br")
            national.feed(cnpj.rows(path))
            national.count(cnpj.rows(path))
        self.assertEqual([c["domain"] for c in national.with_own_domain()], ["acme.com.br", "fora.com.br"])
        self.assertEqual([c["domain"] for c in collector.with_own_domain()], ["acme.com.br"])
        self.assertEqual(collector.stats()["empresas_de_tecnologia_ativas"], 3)

    def test_names_export_and_import(self):
        collector = cnpj.Collector("BA")
        collector.feed([establishment("001", "a@joao.dev.br")])
        companies = collector.with_own_domain()
        cnpj.add_names(companies, [["001", "JOAO SILVA 12345678901", "", "", "0,00", "01", ""]])
        self.assertEqual(cnpj.display_name(companies[0]), "JOAO SILVA")
        companies[0]["trade"] = "=CMD()"
        db = sqlite3.connect(":memory:")
        db.executescript(SCHEMA_KB)
        url = "https://arquivos.receitafederal.gov.br/x/"
        self.assertFalse(cnpj.already_imported(db, "BA", "2026-12"))
        self.assertEqual(cnpj.import_companies(db, companies, "BA", "2026-12", url), 1)
        self.assertEqual(cnpj.import_companies(db, companies, "BA", "2026-12", url), 0)
        self.assertTrue(cnpj.already_imported(db, "BA", "2026-12"))
        self.assertEqual(db.execute("SELECT priority FROM company_priority").fetchone()[0], 3)
        self.assertEqual(db.execute("SELECT homepage FROM companies").fetchone()[0], "https://joao.dev.br/")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "out.csv"
            cnpj.export_csv(companies, {"3849": "Salvador"}, path)
            content = path.read_text(encoding="utf-8-sig")
        self.assertIn("'=CMD(),joao.dev.br,Salvador,6201501,micro,JOAO SILVA", content)
        self.assertNotIn("12345678901", content)
        self.assertNotIn("a@joao", content)


class VisitOrderTests(unittest.TestCase):
    def test_new_companies_do_not_starve_revisits(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        db.executescript(SCHEMA_KB)
        for name, checked, priority in (("micro", None, 3), ("grande", None, 1), ("semente", None, None),
                                        ("outra", None, 3), ("velha1", "2026-01-01", None), ("velha2", "2026-01-02", None), ("morta", "2025-01-01", None)):
            db.execute("INSERT INTO companies VALUES(?,?,?,?,?,?,?)", (name + ".com", name, "https://x", "", "", checked,
                        "unreachable" if name == "morta" else "careers_found" if checked else "pending"))
            if priority:
                db.execute("INSERT INTO company_priority VALUES(?,?)", (name + ".com", priority))
        self.assertEqual([r["name"] for r in pick_visits(db, 4)], ["semente", "grande", "velha1", "velha2"])
        self.assertEqual(len(pick_visits(db, 6)), 6)


class ContinuousTests(unittest.TestCase):
    def test_waits_only_when_there_is_nothing_to_do(self):
        self.assertEqual(pause_after({"visited": 30, "tasks_processed": 0}, 900), 1)
        self.assertEqual(pause_after({"visited": 0, "tasks_processed": 0}, 900), 900)


if __name__ == "__main__":
    unittest.main()
