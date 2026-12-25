"""TOTVS Atração de Talentos (atracaodetalentos.totvs.app/{empresa}) e o portal de vagas Novo Trampo.

A página de cada empresa traz todas as vagas no HTML (o filtro é feito no navegador), então não há paginação.
"""
import re
from html import unescape
from html.parser import HTMLParser

from jobfinder.domain.text import norm

HOST = "atracaodetalentos.totvs.app"
PORTAL_URL = "https://www.novotrampo.com.br/"
SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,60}$")
RESERVED = ("portal", "register-user", "easy-apply", "centraldocandidato", "dist")
NAME = re.compile(r'window\.divulgationName\s*=\s*"([^"\n]{1,200})"')
ITEM_CLASS = "index__job-opportunities__grid__item"
LIST_MARKER = 'id="listJobOpportunities"'
COMPANY_LINK = re.compile(
    r'class="company-link"\s+href="https://' + re.escape(HOST) + r'/([A-Za-z0-9_-]+)(?:\?[^"]*)?"[^>]*>([^<]{1,200})</a>')


class JobList(HTMLParser):
    """Junta os atributos data-* de cada cartão com o link público da vaga que está dentro dele."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "div" and values.get("class") == ITEM_CLASS:
            self.current = values
            self.items.append(values)
        elif tag == "a" and self.current is not None and values.get("data-cy") == "job-opportunity-link":
            self.current["href"] = values.get("href") or ""


def board_url(board):
    return f"https://{HOST}/{board}"


def parse_board(markup, final_url, board):
    """Devolve (nome da empresa, itens). Página que não é a da empresa vira erro: nunca pode encerrar vagas."""
    if "status=404" in final_url or LIST_MARKER not in markup:
        raise ValueError("TOTVS: página de vagas da empresa não encontrada")
    parser = JobList()
    parser.feed(markup)
    prefix = board_url(board).lower() + "/"
    items = [i for i in parser.items if str(i.get("href", "")).lower().startswith(prefix) and i.get("data-code")]
    if parser.items and not items:
        raise ValueError("TOTVS: layout da lista de vagas mudou")
    found = NAME.search(markup)
    return (unescape(found.group(1)).strip() if found else ""), items


def location_of(item):
    if item.get("data-hide-location") == "True":
        return "Remoto"
    city, uf = item.get("data-city-name") or "", item.get("data-state-small-name") or ""
    return ", ".join((city, uf, "BR")) if city and uf else city or uf


def is_talent_pool(title):
    return "banco de talentos" in norm(title)


def portal_companies(markup):
    """(slug, nome) das empresas com vagas em destaque no portal."""
    found = {}
    for slug, name in COMPANY_LINK.findall(markup):
        if SLUG.match(slug) and slug.lower() not in RESERVED:
            found[slug] = unescape(name).strip()
    return sorted(found.items())
