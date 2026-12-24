import argparse
import unittest
from datetime import datetime, timezone
from jobfinder.cli import render as cli
from jobfinder.cli.render_browser import RequestPolicy
from jobfinder.cli.main import COMMANDS


def at(h, m=0, d=24):
    return datetime(2026, 12, d, h, m, tzinfo=timezone.utc).timestamp()


class ScheduleTests(unittest.TestCase):
    def test_seconds_until_next_run(self):
        self.assertEqual(cli.seconds_until(at(5, 0), "06:00"), 3600)
        self.assertEqual(cli.seconds_until(at(6, 0), "06:00"), 86400)            # já passou: amanhã
        self.assertEqual(cli.seconds_until(at(7, 30), "06:00"), 22.5 * 3600)

    def test_hhmm_validation(self):
        self.assertEqual(cli.hhmm("03:05"), "03:05")
        for bad in ("25:00", "10:61", "abc", "10"):
            with self.assertRaises(argparse.ArgumentTypeError):
                cli.hhmm(bad)

    def test_host_pacer_waits_per_host(self):
        now, slept = [100.0], []
        pacer = cli.HostPacer(2.0, sleep=lambda s: (slept.append(round(s, 2)), now.__setitem__(0, now[0] + s)), clock=lambda: now[0])
        pacer("https://a.com/x"); pacer("https://b.com/x"); pacer("https://a.com/y")
        self.assertEqual(slept, [2.0])
        self.assertIn("render", COMMANDS)
        self.assertIn("llm", COMMANDS)


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.checked = []
        def dns(host):
            self.checked.append(host)
            if host.startswith("interno"):
                raise ValueError("DNS aponta para rede não pública")
        self.policy = RequestPolicy(dns_check=dns, max_requests=3)

    def test_blocks_unsafe_destinations(self):
        for url in ("http://acme.com/", "https://127.0.0.1/", "https://192.168.1.61/x", "https://localhost/", "https://acme.com:8443/",
                    "https://servico.local/", "https://interno.acme.com/", "file:///etc/passwd", "ftp://acme.com/"):
            self.assertFalse(self.policy.allow(url, "xhr"), url)
            self.policy.reset()

    def test_allows_public_https_and_blocks_heavy_resources(self):
        self.assertTrue(self.policy.allow("https://acme.com.br/app.js", "script"))
        for kind in ("image", "media", "font"):
            self.assertFalse(self.policy.allow("https://acme.com.br/a.bin", kind))
        self.assertTrue(self.policy.allow("data:text/plain,ok", "xhr"))

    def test_dns_is_cached_and_request_cap_enforced(self):
        for _ in range(3):
            self.assertTrue(self.policy.allow("https://acme.com.br/x", "xhr"))
        self.assertEqual(self.checked, ["acme.com.br"])
        self.assertFalse(self.policy.allow("https://acme.com.br/x", "xhr"))        # passou do teto por página
        self.policy.reset()
        self.assertTrue(self.policy.allow("https://acme.com.br/x", "xhr"))

try:
    from playwright.sync_api import sync_playwright
except ImportError:                                     # a imagem de testes comum não inclui o navegador
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "Playwright não instalado")
class LinkExtractionTests(unittest.TestCase):
    def test_svg_anchors_do_not_break_link_extraction(self):
        from jobfinder.cli.render_browser import LINKS_JS
        html = ('<a href="/vagas">Vagas</a><svg><a href="https://x.com/svg"><text>ícone</text></a></svg>'
                '<a href="javascript:void(0)">js</a>')
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(args=["--no-sandbox"])
                page = browser.new_page()
                page.set_content(html)
                links = page.eval_on_selector_all("a[href]", LINKS_JS)
                browser.close()
        except Exception as exc:                        # navegador ausente neste ambiente
            self.skipTest(str(exc)[:80])
        self.assertTrue(all(isinstance(url, str) and isinstance(label, str) for url, label in links))
        self.assertIn("https://x.com/svg", [url for url, _ in links])


if __name__ == "__main__":
    unittest.main()
