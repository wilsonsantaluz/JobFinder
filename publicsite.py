"""Site público de busca de vagas de tecnologia (somente leitura). Python stdlib.

Escuta em 0.0.0.0 dentro do container; a exposição externa é decidida pelo proxy/túnel.
Sem login, sem cookies, sem JavaScript. Limite de requisições por IP e cache curto.
"""
import argparse
import html
import json
import sqlite3
import time
from collections import deque
from contextlib import closing
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import taxonomy
from ats import VISIBLE_WINDOW

PAGE_SIZE = 25
SITE_NAME = "JobFinder"
SORTS = {"recentes": "ORDER BY recency DESC, p.id DESC", "empresa": "ORDER BY p.company COLLATE NOCASE, recency DESC"}
PERIODS = {"1": 86400, "7": 7 * 86400, "30": 30 * 86400}
CSS = Path(__file__).with_name("site.css")

def esc(value):
    return html.escape(str(value if value is not None else ""), quote=True)

def ago(ts, now=None):
    if not ts:
        return "—"
    delta = max(0, (now or time.time()) - ts)
    if delta < 90:
        return "agora há pouco"
    for unit, size in (("dia", 86400), ("h", 3600), ("min", 60)):
        if delta >= size:
            n = int(delta // size)
            return f"há {n} {unit}" + ("s" if unit == "dia" and n > 1 else "")
    return "agora"

def day(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%d/%m/%Y") if ts else "—"

def readonly(path):
    db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA query_only=ON")
    return db

def arg(q, key, default="", limit=120):
    return q.get(key, [default])[0][:limit].strip()

def filters_from(q):
    return {"q": arg(q, "q"), "familia": arg(q, "familia"), "nivel": arg(q, "nivel"), "modo": arg(q, "modo"),
            "pais": arg(q, "pais"), "empresa": arg(q, "empresa"), "periodo": arg(q, "periodo"),
            "ordem": arg(q, "ordem") if arg(q, "ordem") in SORTS else "recentes"}

def where(f, now):
    clauses = ["p.status='open'", "p.last_seen>=?"]
    params = [now - VISIBLE_WINDOW]
    for term in taxonomy.norm(f["q"]).split()[:6]:
        clauses.append("p.search LIKE ? ESCAPE '\\'")
        params.append("%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
    for key, col, allowed in (("familia", "p.family", taxonomy.FAMILY_LABELS), ("nivel", "p.seniority", taxonomy.SENIORITY_LABELS),
                              ("modo", "p.remote", taxonomy.REMOTE_LABELS)):
        if f[key] in allowed:
            clauses.append(col + "=?")
            params.append(f[key])
    if f["pais"] == "br":
        clauses.append("p.country='BR'")
    elif f["pais"] == "global":
        clauses.append("p.remote='remote' AND p.country=''")
    elif f["pais"] == "br_global":
        clauses.append("(p.country='BR' OR (p.remote='remote' AND p.country=''))")
    if f["empresa"]:
        clauses.append("p.company=?")
        params.append(f["empresa"])
    if f["periodo"] in PERIODS:
        clauses.append("COALESCE(p.posted_at,p.first_seen)>=?")
        params.append(now - PERIODS[f["periodo"]])
    return " WHERE " + " AND ".join(clauses), params

RECENCY = "COALESCE(p.posted_at,p.first_seen) AS recency"

def search(db, f, page, now, size=PAGE_SIZE):
    w, params = where(f, now)
    total = db.execute("SELECT count(*) FROM postings p" + w, params).fetchone()[0]
    rows = db.execute(f"SELECT p.*, {RECENCY} FROM postings p{w} {SORTS[f['ordem']]} LIMIT ? OFFSET ?",
                      [*params, size, (page - 1) * size]).fetchall()
    return rows, total

def facets(db, now):
    base = " WHERE status='open' AND last_seen>=?"
    p = [now - VISIBLE_WINDOW]
    out = {}
    for key, col in (("familia", "family"), ("nivel", "seniority"), ("modo", "remote")):
        out[key] = {r[0]: r[1] for r in db.execute(f"SELECT {col},count(*) FROM postings{base} AND {col}!='' GROUP BY {col}", p)}
    out["pais"] = {"br": db.execute(f"SELECT count(*) FROM postings{base} AND country='BR'", p).fetchone()[0],
                   "global": db.execute(f"SELECT count(*) FROM postings{base} AND remote='remote' AND country=''", p).fetchone()[0]}
    out["total"] = db.execute(f"SELECT count(*) FROM postings{base}", p).fetchone()[0]
    out["companies"] = db.execute(f"SELECT count(DISTINCT company) FROM postings{base}", p).fetchone()[0]
    out["last"] = db.execute("SELECT max(last_ok) FROM ats_boards").fetchone()[0]
    out["new24"] = db.execute(f"SELECT count(*) FROM postings{base} AND baseline=0 AND first_seen>=?", [*p, time.time() - 86400]).fetchone()[0]
    return out

def link_ok(url):
    p = urlsplit(str(url))
    return p.scheme == "https" and bool(p.hostname) and not p.username

# ------------------------------------------------------------------ HTML
def shell(title, body, desc="Vagas de tecnologia verificadas direto nas fontes oficiais das empresas.", q=""):
    return ('<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{esc(title)}</title><meta name="description" content="{esc(desc)}"><meta name="robots" content="index,follow">'
            '<link rel="stylesheet" href="/site.css"><link rel="alternate" type="application/atom+xml" href="/feed.xml" title="Novas vagas"></head><body>'
            '<header class="top"><a class="brand" href="/"><span class="logo">JF</span>JobFinder</a>'
            '<nav><a href="/">Vagas</a><a href="/empresas">Empresas</a><a href="/sobre">Como funciona</a></nav></header>'
            f'<main>{body}</main>'
            '<footer>JobFinder reúne anúncios publicados nos canais oficiais das empresas. Sempre confirme a vaga na página da empresa antes de se candidatar.</footer>'
            '</body></html>')

def qs(f, **over):
    data = {**f, **over}
    return urlencode({k: v for k, v in data.items() if v and not (k == "ordem" and v == "recentes")})

def options(f, key, labels, counts, all_label):
    opts = f'<option value="">{esc(all_label)}</option>'
    for value, label in labels.items():
        n = counts.get(value, 0)
        if n or f[key] == value:
            opts += f'<option value="{esc(value)}"{" selected" if f[key] == value else ""}>{esc(label)} ({n})</option>'
    return f'<label>{esc(all_label.replace("Todas ", "").replace("Todos ", "").capitalize())}<select name="{key}">{opts}</select></label>'

def form(f, fc):
    country = f'<option value="">Qualquer lugar</option>' + "".join(
        f'<option value="{v}"{" selected" if f["pais"] == v else ""}>{esc(l)}</option>'
        for v, l in (("br", f"Brasil ({fc['pais']['br']})"), ("br_global", "Brasil + remoto sem país"), ("global", f"Remoto sem país definido ({fc['pais']['global']})")))
    periods = '<option value="">Qualquer data</option>' + "".join(
        f'<option value="{v}"{" selected" if f["periodo"] == v else ""}>{l}</option>' for v, l in (("1", "Últimas 24 h"), ("7", "Últimos 7 dias"), ("30", "Últimos 30 dias")))
    return ('<form class="search" method="get" action="/"><div class="bar"><input type="search" name="q" value="' + esc(f["q"]) +
            '" placeholder="Cargo, tecnologia, empresa ou cidade — ex.: python sênior, arquiteto de IA, dados" aria-label="Buscar vagas" autofocus><button>Buscar</button></div>'
            '<div class="grid">' + options(f, "familia", taxonomy.FAMILY_LABELS, fc["familia"], "Todas as áreas") +
            options(f, "nivel", taxonomy.SENIORITY_LABELS, fc["nivel"], "Todos os níveis") +
            options(f, "modo", taxonomy.REMOTE_LABELS, fc["modo"], "Todas as modalidades") +
            f'<label>Local<select name="pais">{country}</select></label><label>Publicada<select name="periodo">{periods}</select></label>'
            f'<label>Ordenar<select name="ordem"><option value="recentes">Mais recentes</option><option value="empresa"{" selected" if f["ordem"] == "empresa" else ""}>Empresa (A–Z)</option></select></label>'
            '</div>' + (f'<input type="hidden" name="empresa" value="{esc(f["empresa"])}">' if f["empresa"] else "") + '</form>')

def chips(row):
    out = []
    if row["remote"]:
        out.append(f'<span class="chip remote-{esc(row["remote"])}">{esc(taxonomy.REMOTE_LABELS.get(row["remote"], ""))}</span>')
    if row["seniority"]:
        out.append(f'<span class="chip">{esc(taxonomy.SENIORITY_LABELS.get(row["seniority"], ""))}</span>')
    out.append(f'<span class="chip soft">{esc(taxonomy.FAMILY_LABELS.get(row["family"], ""))}</span>')
    for tag in [t for t in row["tags"].split(",") if t][:4]:
        out.append(f'<span class="chip tag">{esc(tag)}</span>')
    return "".join(out)

def card(row, now):
    new = ""
    if not row["baseline"] and now - row["first_seen"] < 172800:
        new = '<span class="badge-new">Nova</span>'
    when = f"Publicada {day(row['posted_at'])}" if row["posted_at"] else f"Vista pela 1ª vez {ago(row['first_seen'], now)}"
    return (f'<article class="job"><div class="main"><h2><a href="/vaga/{row["id"]}">{esc(row["title"])}</a>{new}</h2>'
            f'<p class="co"><a href="/?{esc(qs(filters_from({}), empresa=row["company"]))}">{esc(row["company"])}</a>'
            f'<span> · {esc(row["location"] or "Local não informado")}</span></p><div class="chips">{chips(row)}</div></div>'
            f'<div class="side"><span>{esc(when)}</span><span class="fresh">Verificada {esc(ago(row["last_seen"], now))}</span></div></article>')

def pager(f, page, total):
    pages = max(1, -(-total // PAGE_SIZE))
    links = []
    if page > 1:
        links.append(f'<a href="/?{esc(qs(f, page=page - 1))}">← Anterior</a>')
    links.append(f"<span>Página {page} de {pages}</span>")
    if page < pages:
        links.append(f'<a href="/?{esc(qs(f, page=page + 1))}">Próxima →</a>')
    return '<nav class="pager">' + "".join(links) + "</nav>"

def page_home(db, q, now):
    f = filters_from(q)
    try:
        page = max(1, min(400, int(arg(q, "page", "1"))))
    except ValueError:
        page = 1
    fc = facets(db, now)
    rows, total = search(db, f, page, now)
    stats = (f'<p class="stats"><strong>{fc["total"]}</strong> vagas abertas em <strong>{fc["companies"]}</strong> empresas · '
             f'<strong>{fc["new24"]}</strong> novas nas últimas 24 h · fontes verificadas {esc(ago(fc["last"], now))}</p>')
    body = '<section class="hero"><h1>Vagas de tecnologia, direto da fonte</h1>' + stats + "</section>" + form(f, fc)
    body += f'<p class="count">{total} resultado{"s" if total != 1 else ""}</p>'
    body += "".join(card(r, now) for r in rows) if rows else '<div class="empty">Nenhuma vaga com esses filtros. Tente menos termos ou outra área.</div>'
    body += pager(f, page, total) if total > PAGE_SIZE else ""
    return 200, "text/html; charset=utf-8", shell("JobFinder — Vagas de tecnologia", body)

def page_job(db, job_id, now):
    row = db.execute("SELECT p.*, b.last_ok FROM postings p LEFT JOIN ats_boards b ON b.ats=p.ats AND b.board=p.board WHERE p.id=?", (job_id,)).fetchone()
    if row is None:
        return 404, "text/html; charset=utf-8", shell("Vaga não encontrada", '<div class="empty">Vaga não encontrada.</div>')
    closed = row["status"] != "open"
    apply = (f'<a class="cta" href="{esc(row["url"])}" rel="nofollow noopener noreferrer" target="_blank">Ver vaga no site da empresa ↗</a>'
             if link_ok(row["url"]) else "")
    notice = ('<p class="warn">Esta vaga não aparece mais na listagem oficial da empresa'
              + (f' (desde {day(row["closed_at"])})' if row["closed_at"] else "") + ". Provavelmente foi encerrada.</p>") if closed else ""
    desc = f'<section class="desc"><h2>Resumo do anúncio</h2><p>{esc(row["description"])}</p></section>' if row["description"] else ""
    body = (f'<a class="back" href="/">← Voltar para as vagas</a><article class="detail"><h1>{esc(row["title"])}</h1>'
            f'<p class="co"><a href="/?{esc(urlencode({"empresa": row["company"]}))}">{esc(row["company"])}</a> · {esc(row["location"] or "Local não informado")}</p>'
            f'<div class="chips">{chips(row)}</div>{notice}{apply}{desc}'
            f'<dl class="meta"><dt>Publicada</dt><dd>{esc(day(row["posted_at"]) if row["posted_at"] else "não informado pela fonte")}</dd>'
            f'<dt>Vista pela 1ª vez</dt><dd>{esc(day(row["first_seen"]))}</dd><dt>Última verificação na fonte</dt><dd>{esc(ago(row["last_seen"], now))}</dd>'
            f'<dt>Fonte</dt><dd>{esc(row["ats"].title())}</dd></dl></article>')
    return 200, "text/html; charset=utf-8", shell(f'{row["title"]} — {row["company"]}', body, desc=f'{row["title"]} em {row["company"]} ({row["location"]})')

def page_companies(db, q, now):
    term = taxonomy.norm(arg(q, "q"))
    rows = db.execute("""SELECT company,count(*) n,max(COALESCE(posted_at,first_seen)) latest FROM postings
        WHERE status='open' AND last_seen>=? AND (?='' OR lower(company) LIKE ?) GROUP BY company ORDER BY n DESC,company LIMIT 400""",
        (now - VISIBLE_WINDOW, term, "%" + term.replace("%", "").replace("_", "") + "%")).fetchall()
    body = ('<h1>Empresas com vagas abertas</h1><form class="search" method="get" action="/empresas"><div class="bar">'
            f'<input type="search" name="q" value="{esc(arg(q, "q"))}" placeholder="Filtrar empresas"><button>Filtrar</button></div></form><div class="companies">')
    body += "".join(f'<a class="co-card" href="/?{esc(urlencode({"empresa": r["company"]}))}"><strong>{esc(r["company"])}</strong>'
                    f'<span>{r["n"]} vaga{"s" if r["n"] != 1 else ""} · última {esc(ago(r["latest"], now))}</span></a>' for r in rows)
    return 200, "text/html; charset=utf-8", shell("Empresas — JobFinder", body + "</div>")

ABOUT = """<h1>Como funciona</h1>
<p>O JobFinder lê periodicamente as <strong>páginas de carreira e as APIs públicas</strong> das empresas (Greenhouse, Lever, Ashby, Workable,
SmartRecruiters, Recruitee e Gupy) e guarda apenas vagas de <strong>tecnologia</strong>: desenvolvimento, dados, IA, DevOps/SRE, segurança, QA,
arquitetura e liderança técnica.</p>
<h2>Frescor das vagas</h2>
<ul><li>Cada fonte é relida a cada <strong>6 horas</strong>. Cada vaga mostra quando foi verificada pela última vez.</li>
<li>Uma vaga some da busca quando deixa de aparecer na listagem oficial da empresa. Falhas de rede <em>não</em> encerram vagas.</li>
<li>Vagas não confirmadas há mais de 3 dias deixam de ser exibidas.</li>
<li>O selo <strong>Nova</strong> indica vagas que surgiram depois da primeira leitura da empresa.</li></ul>
<h2>Limites</h2>
<p>Estar na listagem não garante que a empresa ainda esteja contratando. Datas de publicação dependem da fonte; quando ausentes, mostramos a primeira vez que vimos a vaga.
Nada é enviado em seu nome: você se candidata no site da empresa. Respeitamos robots.txt e limites de acesso de cada site.</p>
<p><a href="/feed.xml">Feed de novas vagas (Atom)</a> · <a href="/api/vagas">API JSON</a></p>"""

def page_about():
    return 200, "text/html; charset=utf-8", shell("Como funciona — JobFinder", '<article class="prose">' + ABOUT + "</article>")

def api_jobs(db, q, now):
    f = filters_from(q)
    try:
        page = max(1, min(400, int(arg(q, "page", "1"))))
    except ValueError:
        page = 1
    rows, total = search(db, f, page, now, size=50)
    items = [{"id": r["id"], "title": r["title"], "company": r["company"], "location": r["location"], "country": r["country"],
              "remote": r["remote"], "family": r["family"], "seniority": r["seniority"], "tags": [t for t in r["tags"].split(",") if t],
              "url": r["url"], "posted_at": r["posted_at"], "first_seen": r["first_seen"], "last_seen": r["last_seen"],
              "is_new": (not r["baseline"]) and now - r["first_seen"] < 172800} for r in rows]
    return 200, "application/json; charset=utf-8", json.dumps({"total": total, "page": page, "page_size": 50, "items": items}, ensure_ascii=False)

def feed(db, q, now):
    f = {**filters_from(q), "ordem": "recentes"}
    rows, _ = search(db, f, 1, now, size=50)
    stamp = lambda t: datetime.fromtimestamp(t or now, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    entries = "".join(
        f'<entry><id>urn:jobfinder:{r["id"]}</id><title>{esc(r["title"])} — {esc(r["company"])}</title>'
        f'<link href="{esc(r["url"])}"/><updated>{stamp(r["first_seen"])}</updated>'
        f'<summary>{esc(r["location"])} · {esc(taxonomy.FAMILY_LABELS.get(r["family"], ""))}</summary></entry>' for r in rows if link_ok(r["url"]))
    xml = ('<?xml version="1.0" encoding="utf-8"?><feed xmlns="http://www.w3.org/2005/Atom"><title>JobFinder — novas vagas</title>'
           f'<id>urn:jobfinder:feed</id><updated>{stamp(now)}</updated>{entries}</feed>')
    return 200, "application/atom+xml; charset=utf-8", xml

# --------------------------------------------------------------- servidor
class Limiter:
    def __init__(self, per_minute=120):
        self.per_minute, self.hits = per_minute, {}
    def allow(self, ip, now=None):
        now = time.monotonic() if now is None else now
        q = self.hits.setdefault(ip, deque())
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= self.per_minute:
            return False
        q.append(now)
        if len(self.hits) > 20000:
            self.hits = {k: v for k, v in self.hits.items() if v and now - v[-1] <= 60}
        return True

class Cache:
    def __init__(self, ttl=30):
        self.ttl, self.items = ttl, {}
    def get(self, key, now=None):
        hit = self.items.get(key)
        return hit[1] if hit and (time.monotonic() if now is None else now) - hit[0] < self.ttl else None
    def put(self, key, value, now=None):
        if len(self.items) > 500:
            self.items.clear()
        self.items[key] = (time.monotonic() if now is None else now, value)

def route(db, path, query, now):
    if path == "/":
        return page_home(db, query, now)
    if path.startswith("/vaga/"):
        tail = path[6:]
        return page_job(db, int(tail), now) if tail.isdigit() and len(tail) < 12 else (404, "text/plain; charset=utf-8", "Not found")
    if path == "/empresas":
        return page_companies(db, query, now)
    if path == "/sobre":
        return page_about()
    if path == "/api/vagas":
        return api_jobs(db, query, now)
    if path == "/feed.xml":
        return feed(db, query, now)
    return 404, "text/plain; charset=utf-8", "Not found"

def handler(db_path, trust_proxy=False, per_minute=120):
    limiter, cache = Limiter(per_minute), Cache()
    class Handler(BaseHTTPRequestHandler):
        server_version = "JobFinder"
        def client_ip(self):
            if trust_proxy:
                return (self.headers.get("CF-Connecting-IP") or self.headers.get("X-Forwarded-For", "").split(",")[0].strip()
                        or self.client_address[0])
            return self.client_address[0]
        def send(self, status, ctype, body, head=False, extra=None):
            data = body if isinstance(body, bytes) else body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if not head:
                self.wfile.write(data)
        def serve(self, head):
            p = urlsplit(self.path)
            if p.path == "/health":
                try:
                    with closing(readonly(db_path)) as db:
                        db.execute("SELECT 1 FROM postings LIMIT 1").fetchone()
                    return self.send(200, "application/json", b'{"status":"ok"}', head, {"Cache-Control": "no-store"})
                except sqlite3.Error:
                    return self.send(503, "application/json", b'{"status":"unavailable"}', head)
            if p.path == "/site.css":
                return self.send(200, "text/css; charset=utf-8", CSS.read_bytes(), head, {"Cache-Control": "public, max-age=3600"})
            if not limiter.allow(self.client_ip()):
                return self.send(429, "text/plain; charset=utf-8", "Muitas requisições. Tente novamente em instantes.", head, {"Retry-After": "30"})
            key = p.path + "?" + p.query
            cached = cache.get(key)
            if cached is None:
                try:
                    with closing(readonly(db_path)) as db:
                        cached = route(db, p.path, parse_qs(p.query, max_num_fields=20), time.time())
                except (sqlite3.Error, OSError, ValueError):
                    return self.send(503, "text/plain; charset=utf-8", "Serviço temporariamente indisponível.", head, {"Retry-After": "60"})
                if cached[0] == 200:
                    cache.put(key, cached)
            status, ctype, body = cached
            self.send(status, ctype, body, head, {"Cache-Control": "public, max-age=60" if status == 200 else "no-store"})
        def do_GET(self):
            self.serve(False)
        def do_HEAD(self):
            self.serve(True)
        def do_POST(self):
            try:
                remaining = min(int(self.headers.get("Content-Length") or 0), 65536)
            except ValueError:
                remaining = 0
            while remaining > 0:                      # esvazia o corpo para não resetar a conexão do cliente
                chunk = self.rfile.read(min(remaining, 8192))
                if not chunk:
                    break
                remaining -= len(chunk)
            self.send(405, "text/plain; charset=utf-8", "Método não permitido", extra={"Allow": "GET, HEAD"})
        do_PUT = do_DELETE = do_PATCH = do_POST
        def log_message(self, fmt, *args):
            pass
    return Handler

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", default="jobfinder.sqlite3")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=18770)
    p.add_argument("--trust-proxy", action="store_true", help="usar CF-Connecting-IP para o limite por IP")
    p.add_argument("--rate", type=int, default=120, help="requisições por minuto por IP")
    a = p.parse_args()
    server = ThreadingHTTPServer((a.host, a.port), handler(a.db, a.trust_proxy, a.rate))
    print(f"JobFinder site: http://{a.host}:{a.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
