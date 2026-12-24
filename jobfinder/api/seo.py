"""SEO, injeção de meta tags/OpenGraph/JSON-LD na SPA, robots.txt, sitemap.xml e feed Atom."""
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from jobfinder.api.security import link_ok
from jobfinder.domain import taxonomy
from jobfinder.domain.text import esc
from jobfinder.ingestion.ats import VISIBLE_WINDOW

_DEFAULT_SHELL = (
    '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">'
    '<meta name="viewport" content="width=device-width,initial-scale=1">'
    "<title>JobFinder</title>"
    '<meta name="description" content="Vagas de tecnologia direto da fonte.">'
    '</head><body><div id="root"></div></body></html>'
)
_TITLE_RE = re.compile(r"<title>.*?</title>", re.S | re.I)
_DESC_RE = re.compile(r'<meta\s+name="description"\s+content="[^"]*"\s*/?>', re.I)


def render_spa_html(
    dist_dir: Path | None,
    filename: str = "index.html",
    *,
    title: str = "JobFinder — Vagas de tecnologia",
    description: str = "Vagas de tecnologia verificadas direto nas fontes oficiais das empresas.",
    canonical_url: str | None = None,
    json_ld: dict | None = None,
    og_type: str = "website",
) -> str:
    html_text = _DEFAULT_SHELL
    if dist_dir is not None:
        target = dist_dir / filename
        if target.is_file():
            html_text = target.read_text(encoding="utf-8")

    safe_title = esc(title)
    safe_desc = esc(description)
    if _TITLE_RE.search(html_text):
        html_text = _TITLE_RE.sub(f"<title>{safe_title}</title>", html_text, count=1)
    if _DESC_RE.search(html_text):
        html_text = _DESC_RE.sub(f'<meta name="description" content="{safe_desc}" />', html_text, count=1)

    tags = [
        f'<meta property="og:title" content="{safe_title}" />',
        f'<meta property="og:description" content="{safe_desc}" />',
        f'<meta property="og:type" content="{esc(og_type)}" />',
    ]
    if canonical_url:
        safe_url = esc(canonical_url)
        tags.append(f'<meta property="og:url" content="{safe_url}" />')
        tags.append(f'<link rel="canonical" href="{safe_url}" />')
    if json_ld:
        encoded = json.dumps(json_ld, ensure_ascii=False).replace("</", "<\\/")
        tags.append(f'<script type="application/ld+json">{encoded}</script>')

    injection = "\n    ".join(tags) + "\n  </head>"
    return re.sub(r"</head>", injection, html_text, count=1, flags=re.I)


def build_job_json_ld(row: dict, canonical_url: str) -> dict:
    data: dict = {
        "@context": "https://schema.org",
        "@type": "JobPosting",
        "title": row["title"],
        "hiringOrganization": {"@type": "Organization", "name": row["company"]},
        "url": canonical_url,
    }
    if row.get("description"):
        data["description"] = row["description"]
    if row.get("posted_at"):
        data["datePosted"] = datetime.fromtimestamp(row["posted_at"], timezone.utc).strftime("%Y-%m-%d")
    if row.get("remote") == "remote":
        data["jobLocationType"] = "TELECOMMUTE"
    if row.get("city") or row.get("location"):
        data["jobLocation"] = {
            "@type": "Place",
            "address": {
                "@type": "PostalAddress",
                "addressLocality": row.get("city") or row.get("location") or "",
                "addressRegion": row.get("uf") or "",
                "addressCountry": row.get("country") or "",
            },
        }
    return data


def build_robots(public_url: str) -> str:
    return (
        "User-agent: *\nAllow: /\n"
        "Disallow: /ir/\nDisallow: /conta\nDisallow: /cadastro\nDisallow: /entrar\n"
        "Disallow: /recuperar\nDisallow: /api/\nDisallow: /comentario/\n"
        f"Sitemap: {public_url}/sitemap.xml\n"
    )


def build_sitemap(db, now: float, public_url: str) -> str:
    urls: list[tuple[str, float | None]] = [(public_url + p, None) for p in ("/", "/empresas", "/sobre", "/privacidade")]
    rows = db.execute(
        "SELECT id,last_seen FROM postings WHERE status='open' AND last_seen>=? ORDER BY last_seen DESC LIMIT 20000",
        (now - VISIBLE_WINDOW,),
    )
    for r in rows:
        urls.append((f"{public_url}/vaga/{r['id']}", r["last_seen"]))
    items = "".join(
        f"<url><loc>{esc(u)}</loc>"
        + (f"<lastmod>{datetime.fromtimestamp(m, timezone.utc).strftime('%Y-%m-%d')}</lastmod>" if m else "")
        + "</url>"
        for u, m in urls
    )
    return '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + items + "</urlset>"


def build_atom_feed(rows, now: float, place_fn) -> str:
    def stamp(ts):
        return datetime.fromtimestamp(ts or now, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    entries = "".join(
        f'<entry><id>urn:jobfinder:{r["id"]}</id><title>{esc(r["title"])} — {esc(r["company"])}</title>'
        f'<link href="{esc(r["url"])}"/><updated>{stamp(r["first_seen"])}</updated>'
        f'<summary>{esc(place_fn(r))} · {esc(taxonomy.FAMILY_LABELS.get(r["family"], ""))}</summary></entry>'
        for r in rows
        if link_ok(r["url"])
    )
    return (
        '<?xml version="1.0" encoding="utf-8"?><feed xmlns="http://www.w3.org/2005/Atom">'
        "<title>JobFinder — novas vagas</title>"
        f"<id>urn:jobfinder:feed</id><updated>{stamp(now)}</updated>{entries}</feed>"
    )
