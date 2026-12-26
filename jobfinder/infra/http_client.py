"""Cliente HTTP seguro com rate limit por host, robots.txt e proteção SSRF."""
import ipaddress
import json
import socket
import ssl
import time
from http.client import HTTPException, IncompleteRead
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener
from urllib.robotparser import RobotFileParser

from jobfinder.domain.text import norm
from jobfinder.paths import CONFIG_DIR

# Domínios excluídos (vazio por decisão do proprietário em 2026-12-23; robots.txt e limites por host continuam valendo).
BLOCKED = ()
USER_AGENT = "JobFinder/0.2 (+https://jobfinder.wrluz.com; job search crawler)"


def tls_handler():
    """Verificação normal de certificado, mais os intermediários públicos que alguns sites deixam de enviar."""
    context = ssl.create_default_context()
    for pem in sorted((CONFIG_DIR / "certs").glob("*.pem")):
        context.load_verify_locations(cafile=str(pem))
    return HTTPSHandler(context=context)


def check_url(url):
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    if parsed.scheme != "https" or not host or parsed.username or parsed.password:
        raise ValueError("URL HTTPS válida necessária")
    if any(word in norm(host) for word in BLOCKED):
        raise ValueError("Domínio excluído: " + host)
    return host


def domain_key(host):
    host = host.lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    return host


def same_site(host, domain):
    host = domain_key(host)
    domain = domain_key(domain)
    return host == domain or host.endswith("." + domain)


def safe_url(url):
    host = check_url(url)
    parsed = urlsplit(url)
    if parsed.port not in (None, 443) or "." not in host:
        raise ValueError("URL não pública ou porta não autorizada")
    if host.endswith((".local", ".internal", ".localhost", ".test")):
        raise ValueError("Domínio local")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError("Endereços IP diretos não permitidos")
    return host


def canonical(url):
    host = safe_url(url)
    p = urlsplit(url)
    return urlunsplit(("https", host, p.path or "/", p.query, ""))


def assert_public_dns(host):
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
        raise ValueError("DNS aponta para rede não pública")


class GuardedRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Client:
    max_bytes = 5_000_000

    def __init__(self, interval=1.0):
        self.opener = build_opener(tls_handler(), GuardedRedirect())
        self.interval = interval
        self.last_request = {}
        self.robots = {}

    def get(self, url, headers=None):
        host = check_url(url)
        delay = self.interval - (time.monotonic() - self.last_request.get(host, 0))
        if delay > 0:
            time.sleep(delay)
        self.last_request[host] = time.monotonic()
        req = Request(url, headers={**(headers or {}), "User-Agent": USER_AGENT, "Accept": "*/*"})
        try:
            return self._fetch(req)
        except IncompleteRead as exc:
            raise OSError("Resposta truncada pelo servidor") from exc
        except HTTPException as exc:
            # InvalidURL (redirect com caracteres inválidos), BadStatusLine etc. são falhas do site, não do crawler:
            # viram OSError para entrar na fila de retry em vez de derrubar o processo.
            raise OSError(f"Resposta HTTP inválida: {exc}") from exc

    def _fetch(self, req):
        with self.opener.open(req, timeout=20) as response:
            check_url(response.url)
            raw = response.read(self.max_bytes + 1)
            if len(raw) > self.max_bytes:
                raise ValueError("Resposta excede limite de tamanho")
            return raw.decode("utf-8", errors="replace"), response.url

    def json(self, url, headers=None):
        raw, _ = self.get(url, headers)
        return json.loads(raw)

    def can_fetch(self, url):
        """Consulta (com cache) o robots.txt do host; usado também por quem renderiza páginas fora deste cliente."""
        host = check_url(url)
        if host not in self.robots:
            parser = RobotFileParser()
            try:
                raw, _ = self.get("https://" + host + "/robots.txt")
                parser.parse(raw.splitlines())
            except HTTPError as exc:
                if exc.code != 404:
                    raise
                parser.parse([])
            self.robots[host] = parser
        return self.robots[host].can_fetch("JobFinder", url)

    def page(self, url):
        if not self.can_fetch(url):
            raise PermissionError("robots.txt não permite a coleta desta página")
        return self.get(url)


class DiscoveryClient(Client):
    """No cross-domain redirect; validate DNS and rate-limit each explicit request."""

    def __init__(self, interval=1.0):
        class NoRedirect(HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None
        super().__init__(interval)
        self.opener = build_opener(tls_handler(), NoRedirect())

    def get(self, url, headers=None):
        host = safe_url(url)
        for _ in range(5):
            assert_public_dns(safe_url(url))
            try:
                return super().get(url, headers)
            except HTTPError as exc:
                if exc.code not in (301, 302, 303, 307, 308) or not exc.headers.get("Location"):
                    raise
                target = canonical(urljoin(url, exc.headers["Location"]))
                if domain_key(safe_url(target)) != domain_key(host):
                    raise ValueError("Redirecionamento externo exige revisão: " + target)
                url = target
        raise ValueError("Excesso de redirecionamentos")
