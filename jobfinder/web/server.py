"""Infraestrutura HTTP compartilhada: servidor com limite de concorrência e utilitários de resposta."""
import threading
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit

MAX_CONCURRENT = 48          # conexões simultâneas; o excedente recebe 503 imediato em vez de enfileirar threads
IDLE_TIMEOUT = 15            # segundos por socket (barra conexões lentas)


def resp(status, ctype, body, headers=None):
    return status, ctype, body, headers or {}


def redirect(location, status=303, headers=None):
    return resp(status, "text/plain; charset=utf-8", "", {"Location": location, **(headers or {})})


def arg(q, key, default="", limit=120):
    return q.get(key, [default])[0][:limit].strip()


def safe_next(value):
    """Só caminhos internos (evita redirecionamento aberto)."""
    value = value or ""
    if value.startswith("/") and not value.startswith("//") and "\\" not in value and len(value) < 200 and value.isprintable():
        return value
    return "/"


def link_ok(url):
    p = urlsplit(str(url))
    return p.scheme == "https" and bool(p.hostname) and not p.username


def page_number(q, default_max=400):
    try:
        return max(1, min(default_max, int(arg(q, "page", "1"))))
    except ValueError:
        return 1


class BoundedServer(ThreadingHTTPServer):
    """ThreadingHTTPServer com teto de conexões simultâneas: acima dele responde 503 na hora, sem criar thread."""
    daemon_threads = True
    request_queue_size = 64

    def __init__(self, *args, limit=MAX_CONCURRENT, **kw):
        self._slots = threading.BoundedSemaphore(limit)
        super().__init__(*args, **kw)

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            try:
                request.settimeout(2)
                request.sendall(b"HTTP/1.1 503 Service Unavailable\r\nRetry-After: 5\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            except OSError:
                pass
            self.shutdown_request(request)
            return
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()
