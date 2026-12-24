"""Testes de arquitetura: guardrails, modelos/ports de domínio, caminhos e CLI unificada."""
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from dataclasses import FrozenInstanceError
from pathlib import Path

from jobfinder import paths
from jobfinder.accounts import Accounts
from jobfinder.cli import main as cli_main
from jobfinder.domain import (
    AtsAdapter,
    BoardStatus,
    ClockPort,
    HttpClientPort,
    JobPostingData,
    MailerPort,
    RateLimiterPort,
    SearchFilters,
    TurnstileVerifierPort,
)
from jobfinder.web import public as public_web
from tools import check_guardrails


class ArchitectureTests(unittest.TestCase):
    def test_all_guardrails_pass(self):
        violations = check_guardrails.run_all_checks(paths.REPO_ROOT)
        self.assertEqual(violations, [], "Violações de guardrails:\n" + "\n".join(violations))

    def test_domain_models_are_immutable(self):
        job = JobPostingData(ext_id="1", title="Backend Engineer", url="https://example.com/1")
        filters = SearchFilters(q="python")
        status = BoardStatus(ats="greenhouse", board="acme", state="active", listed=5, tech=3)
        self.assertEqual((job.ext_id, filters.ordem, status.state), ("1", "recentes", "active"))
        with self.assertRaises(FrozenInstanceError):
            job.title = "Mutado"
        with self.assertRaises(FrozenInstanceError):
            filters.q = "java"

    def test_domain_ports_are_exported(self):
        for port in (ClockPort, HttpClientPort, AtsAdapter, RateLimiterPort, TurnstileVerifierPort, MailerPort):
            self.assertTrue(getattr(port, "_is_protocol", False), f"{port} deveria ser um typing.Protocol")

    def test_paths_and_css_version(self):
        for target in (
            paths.CONFIG_DIR,
            paths.ASSETS_DIR,
            paths.STATIC_DIR,
            paths.SITE_CSS,
            paths.DASHBOARD_CSS,
            paths.BRAND_SVG,
            paths.DEFAULT_DISCOVERY_CONFIG,
            paths.DEFAULT_ATS_SEEDS,
            paths.DEFAULT_COMPANIES_CONFIG,
        ):
            self.assertTrue(target.exists(), f"Caminho ausente: {target}")
        self.assertNotEqual(public_web.CSS_VERSION, "0")

    def test_unified_cli_help_and_moderate_smoke(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(cli_main.main(["--help"]), 0)
        out = buf.getvalue()
        for cmd in ("site", "catalog", "dashboard", "backup", "moderate", "discover", "legacy-scan"):
            self.assertIn(cmd, out)

        with tempfile.TemporaryDirectory() as tmp:
            users_db = str(Path(tmp) / "users.sqlite3")
            Accounts(users_db)
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = cli_main.main(["moderate", "--users-db", users_db, "list"])
            self.assertEqual(code, 0)
            self.assertIn("0 comentário(s)", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
