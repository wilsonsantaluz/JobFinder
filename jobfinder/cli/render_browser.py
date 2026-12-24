"""Adaptador Playwright/Chromium da porta PageRendererPort. ÚNICO arquivo do projeto que importa `playwright`.

Cada requisição do navegador passa pela mesma política anti-SSRF do crawler: HTTPS na porta 443, host público
(DNS validado), nada de IP literal ou domínio local. Imagens, mídia e fontes são bloqueadas (economia de memória).
"""
import time
from urllib.parse import urlsplit

from jobfinder.domain.models import RenderedPage
from jobfinder.infra.http_client import USER_AGENT, assert_public_dns, safe_url

BLOCKED_TYPES = {"image", "media", "font"}
CHROMIUM_ARGS = ["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--mute-audio", "--no-first-run"]
MAX_TEXT = 200_000
# `href` de <a> dentro de SVG é um objeto (SVGAnimatedString): resolve o atributo e devolve sempre texto.
LINKS_JS = """els => els.map(e => {
  let url = '';
  try { url = new URL(e.getAttribute('href') || '', document.baseURI).href; } catch (err) { url = ''; }
  const label = e.innerText || e.getAttribute('aria-label') || e.getAttribute('title') || '';
  return [url, String(label).trim().slice(0, 200)];
})"""


class RequestPolicy:
    """Decide se uma requisição do navegador pode sair. Testável sem Playwright."""

    def __init__(self, dns_check=assert_public_dns, max_requests=150, clock=time.monotonic, dns_ttl=300):
        self.dns_check, self.max_requests, self.clock, self.dns_ttl = dns_check, max_requests, clock, dns_ttl
        self.dns, self.count = {}, 0

    def reset(self):
        self.count = 0

    def allow(self, url, resource_type):
        if url.startswith(("data:", "about:blank")):
            return True
        if resource_type in BLOCKED_TYPES:
            return False
        self.count += 1
        if self.count > self.max_requests:
            return False
        try:
            host = safe_url(url)
            now = self.clock()
            checked = self.dns.get(host)
            if checked is None or now - checked > self.dns_ttl:
                self.dns_check(host)
                self.dns[host] = now
        except (ValueError, OSError):
            return False
        return True


class PlaywrightRenderer:
    def __init__(self, timeout_ms=25_000, policy=None):
        self.timeout_ms = timeout_ms
        self.policy = policy or RequestPolicy()
        self._pw = self._browser = None

    def _start(self):
        if self._browser is None:
            from playwright.sync_api import sync_playwright            # importação tardia: o resto do projeto não depende dela
            self._pw = sync_playwright().start()
            self._browser = self._pw.chromium.launch(headless=True, args=CHROMIUM_ARGS)
        return self._browser

    def render(self, url):
        from playwright.sync_api import Error as PlaywrightError, TimeoutError as PlaywrightTimeout
        safe_url(url)
        context = self._start().new_context(user_agent=USER_AGENT, locale="pt-BR", viewport={"width": 1280, "height": 900},
                                            service_workers="block", accept_downloads=False)
        self.policy.reset()
        try:
            page = context.new_page()
            page.route("**/*", lambda route: route.continue_() if self.policy.allow(route.request.url, route.request.resource_type) else route.abort())
            page.set_default_timeout(self.timeout_ms)
            try:
                page.goto(url, wait_until="domcontentloaded")
                self._settle(page, PlaywrightTimeout)
                html = page.content()
                text = page.inner_text("body")[:MAX_TEXT]
                links = tuple((h, t) for h, t in page.eval_on_selector_all("a[href]", LINKS_JS) if isinstance(h, str) and urlsplit(h).scheme == "https")
                return RenderedPage(page.url, html, text, links)
            except PlaywrightTimeout as exc:
                raise TimeoutError(f"tempo esgotado ao renderizar {url}") from exc
            except PlaywrightError as exc:
                raise OSError(f"falha do navegador: {str(exc)[:200]}") from exc
        finally:
            context.close()

    @staticmethod
    def _settle(page, timeout_error):
        """Espera a rede acalmar e rola a página para disparar listas com carregamento preguiçoso."""
        try:
            page.wait_for_load_state("networkidle", timeout=8_000)
        except timeout_error:
            pass
        for _ in range(3):
            page.mouse.wheel(0, 4000)
            page.wait_for_timeout(600)

    def close(self):
        if self._browser:
            self._browser.close()
        if self._pw:
            self._pw.stop()
        self._browser = self._pw = None
