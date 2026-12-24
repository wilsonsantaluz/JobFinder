"""Parsers de HTML e adaptadores para diretórios setoriais de empresas."""
import json
import re
from html.parser import HTMLParser
from urllib.parse import parse_qs, urljoin, urlsplit, urlunsplit

from jobfinder.domain.text import norm
from jobfinder.infra.http_client import canonical, safe_url, same_site

SOCIAL = ("facebook.com", "instagram.com", "linkedin.com", "youtube.com", "twitter.com", "x.com",
          "google.com", "maps.google.com", "whatsapp.com", "wa.me", "tiktok.com", "github.com",
          "indeed.com", "glassdoor.com", "catho.com.br", "infojobs.com.br", "linktr.ee",
          "jobs.lever.co", "greenhouse.io", "ashbyhq.com", "quickin.io", "workdayjobs.com",
          "gupy.io", "recruitee.com", "workable.com", "smartrecruiters.com", "inhire.app", "vagas.solides.com.br")
MEMBER = re.compile(r"^(?:acessar o site d[eaou]s?\s+(.+?)|visit the\s+(.+?)\s+website)"
                    r"(?:\s*\([^)]*\))?$", re.I)
ACATE_PROFILE = "/associados/associado/"


class Document(HTMLParser):
    def __init__(self, markup):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.anchor = None
        self.ld = []
        self.script = None
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and attrs.get("href"):
            self.anchor = [attrs["href"], attrs.get("aria-label") or attrs.get("title") or "", []]
        if tag == "script" and attrs.get("type", "").lower() == "application/ld+json":
            self.script = []

    def handle_data(self, data):
        if self.anchor is not None:
            self.anchor[2].append(data)
        if self.script is not None:
            self.script.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.anchor is not None:
            href, label, text = self.anchor
            self.links.append((href, label or " ".join(text).strip()))
            self.anchor = None
        if tag == "script" and self.script is not None:
            try:
                self.ld.append(json.loads("".join(self.script)))
            except ValueError:
                pass
            self.script = None


def candidate_site(raw, base):
    """HTTPS candidates only; an HTTP link is an observed lead, not proof HTTPS works."""
    raw = raw.strip()
    if raw.startswith("www."):
        raw = "https://" + raw
    url = urljoin(base, raw)
    p = urlsplit(url)
    if p.scheme == "http":
        url = urlunsplit(("https", p.netloc, p.path, p.query, p.fragment))
    try:
        url = canonical(url)
        host = safe_url(url)
        if len(host.rsplit(".", 1)[-1]) < 2:
            return None
        if same_site(host, safe_url(base)) or any(same_site(host, x) for x in SOCIAL):
            return None
        return url
    except (ValueError, TypeError):
        return None


def member_links(markup, base):
    """Only clearly labelled official member website anchors, not arbitrary directory links."""
    for href, label in Document(markup).links:
        m = MEMBER.match(" ".join(label.split()))
        if not m:
            continue
        try:
            url = canonical(urljoin(base, href))
            host = safe_url(url)
            if same_site(host, safe_url(base)) or any(same_site(host, x) for x in SOCIAL):
                continue
        except ValueError:
            continue
        yield (m.group(1) or m.group(2), url)


class TableParser(HTMLParser):
    """Extract cell text and links; consume only explicitly named company/site tables."""

    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self.table = None
        self.row = None
        self.cell = None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.table = []
        elif tag == "tr" and self.table is not None:
            self.row = []
        elif tag in ("th", "td") and self.row is not None:
            self.cell = [[], []]
        elif tag == "a" and self.cell is not None:
            href = dict(attrs).get("href")
            if href:
                self.cell[1].append(href)

    def handle_data(self, data):
        if self.cell is not None:
            self.cell[0].append(data)

    def handle_endtag(self, tag):
        if tag in ("th", "td") and self.cell is not None and self.row is not None:
            self.row.append((" ".join(" ".join(self.cell[0]).split()), self.cell[1]))
            self.cell = None
        elif tag == "tr" and self.row is not None and self.table is not None:
            self.table.append(self.row)
            self.row = None
        elif tag == "table" and self.table is not None:
            self.tables.append(self.table)
            self.table = None


class HeadingMemberParser(HTMLParser):
    """Association cards: company heading followed by explicit member website link."""

    def __init__(self, markup, base):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.heading = None
        self.name = ""
        self.anchor = None
        self.members = []
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.name = ""
            self.heading = [] if tag == "h4" else None
        elif tag == "a" and self.name:
            href = dict(attrs).get("href")
            if href:
                self.anchor = [href, dict(attrs).get("aria-label", ""), []]

    def handle_data(self, data):
        if self.heading is not None:
            self.heading.append(data)
        if self.anchor is not None:
            self.anchor[2].append(data)

    def handle_endtag(self, tag):
        if tag == "h4" and self.heading is not None:
            self.name = " ".join(" ".join(self.heading).split())
            self.heading = None
        elif tag == "a" and self.anchor is not None:
            href, label, parts = self.anchor
            self.anchor = None
            label = norm(" ".join((label or " ".join(parts)).split()))
            if label == "site do associado" and self.name:
                url = candidate_site(href, self.base)
                if url:
                    self.members.append((self.name, url))
                    self.name = ""


def heading_members(markup, base):
    return HeadingMemberParser(markup, base).members


def table_members(html, base):
    for table in TableParser(html).tables:
        if not table:
            continue
        header = [norm(cell[0]) for cell in table[0]]
        name_idx = next((i for i, x in enumerate(header) if x in ("associada", "associado", "empresa", "nome")), None)
        site_idx = next((i for i, x in enumerate(header) if x in ("site", "website", "site oficial")), None)
        if name_idx is None or site_idx is None:
            continue
        for row in table[1:]:
            if len(row) <= max(name_idx, site_idx):
                continue
            name = row[name_idx][0].strip()
            text, links = row[site_idx]
            if not name:
                continue
            raw_values = links or [text]
            for raw in raw_values:
                if not raw.startswith(("www.", "http://", "https://")):
                    continue
                url = candidate_site(raw, base)
                if url:
                    yield name, url
                    break


def acate_links(html, base):
    profiles = {}
    pages = set()
    for href, label in Document(html).links:
        try:
            url = canonical(urljoin(base, href))
            if not same_site(safe_url(url), safe_url(base)):
                continue
            p = urlsplit(url)
            if p.path.rstrip("/") == ACATE_PROFILE.rstrip("/") and parse_qs(p.query).get("a"):
                if label and norm(label) not in ("saiba mais", "ver mais", "leia mais"):
                    profiles[url] = label
            elif p.path.rstrip("/") == "/associados":
                pg = parse_qs(p.query).get("pg", [])
                if pg and pg[0].isdigit() and 1 <= int(pg[0]) <= 10000:
                    pages.add(url)
        except (ValueError, TypeError):
            continue
    return profiles, pages


def profile_websites(html, base):
    """Profile must explicitly label its company site, not arbitrary footer links."""
    candidates = set()
    for href, label in Document(html).links:
        text = norm(label).strip()
        if not (text in ("site", "website", "site oficial", "visitar site", "acessar site", "site da empresa", "site do associado")
                or text.startswith(("www.", "http://", "https://"))):
            continue
        url = candidate_site(href, base)
        if url:
            candidates.add(url)
    return candidates
