"""Site público de busca de vagas de tecnologia, com contas opcionais. Python stdlib.

Vagas: banco jobfinder.sqlite3 aberto SOMENTE para leitura. Contas/histórico: users.sqlite3 (accounts.py),
gravado apenas por este processo. Sem JavaScript; cookie de sessão só para quem cria conta.
"""
import argparse
import html
import json
import sqlite3
import threading
import time
import urllib.request
from collections import deque
from contextlib import closing
from datetime import datetime, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
import urllib.error

import accounts as acc
import mailer
from mailer import one_line
import taxonomy
from ats import VISIBLE_WINDOW
from site_ui import icon, company_mark, metric

PAGE_SIZE = 25
SORTS = {"recentes": "ORDER BY recency DESC, p.id DESC", "empresa": "ORDER BY p.company COLLATE NOCASE, recency DESC"}
PERIODS = {"1": 86400, "7": 7 * 86400, "30": 30 * 86400}
CSS = Path(__file__).with_name("site.css")
PUBLIC_URL = "https://jobfinder.wrluz.com"
PHOTO = Path(__file__).with_name("assets") / "wilson.jpg"
BRAND = Path(__file__).with_name("assets") / "brand.svg"
OWNER_EMAIL = "wilsonluzdev@gmail.com"
MAX_CONCURRENT = 48          # conexões simultâneas; o excedente recebe 503 imediato em vez de enfileirar threads
IDLE_TIMEOUT = 15            # segundos por socket (barra conexões lentas)
COOKIE = "jf_session"
TURNSTILE_VERIFY = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
TURNSTILE_CSP = ("default-src 'none'; img-src 'self'; style-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'; "
                 "script-src https://challenges.cloudflare.com; frame-src https://challenges.cloudflare.com; "
                 "connect-src https://challenges.cloudflare.com")

def load_turnstile(path):
    """Lê {"sitekey","secret"}; ausente ou inválido = Turnstile desligado (as chaves nunca ficam no git)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("sitekey") and data.get("secret"):
            return {"sitekey": str(data["sitekey"]), "secret": str(data["secret"])}
    except (OSError, ValueError, AttributeError):
        pass
    return None

def turnstile_verify(secret, token, ip=""):
    """Confirma o desafio no servidor da Cloudflare. Qualquer falha de rede conta como reprovado."""
    if not token or len(token) > 2048:
        return False
    body = urlencode({"secret": secret, "response": token, **({"remoteip": ip} if ip else {})}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(TURNSTILE_VERIFY, data=body), timeout=8) as r:
            return json.loads(r.read(20000)).get("success") is True
    except (urllib.error.URLError, OSError, ValueError):
        return False
CACHEABLE = ("/", "/empresas", "/sobre", "/privacidade", "/api/vagas", "/feed.xml", "/robots.txt", "/sitemap.xml")

def css_version():
    import hashlib
    try:
        return hashlib.sha1(CSS.read_bytes() + BRAND.read_bytes()).hexdigest()[:10]
    except OSError:
        return "0"

CSS_VERSION = css_version()          # muda a URL do CSS a cada alteração: navegadores e Cloudflare não servem versão velha
EMAIL_LINK = f'<!--email_off--><a href="mailto:{OWNER_EMAIL}">{OWNER_EMAIL}</a><!--/email_off-->'   # sem ofuscação do Cloudflare (nosso CSP bloqueia o script que a desfaz)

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

def safe_next(value):
    """Só caminhos internos (evita redirecionamento aberto)."""
    value = value or ""
    if value.startswith("/") and not value.startswith("//") and "\\" not in value and len(value) < 200 and value.isprintable():
        return value
    return "/"

class Ctx:
    """Contexto de uma requisição: quem está logado e tokens CSRF."""
    def __init__(self, accounts=None, token="", user=None, sitekey="", mail=False):
        self.accounts, self.token, self.user, self.sitekey, self.mail = accounts, token, user, sitekey, mail
    @property
    def on(self):
        return self.accounts is not None
    @property
    def csrf(self):
        if not self.on:
            return ""
        return self.accounts.csrf_for_session(self.token) if self.user else self.accounts.csrf_anonymous()

def filters_from(q):
    return {"q": arg(q, "q"), "familia": arg(q, "familia"), "nivel": arg(q, "nivel"), "modo": arg(q, "modo"),
            "pais": arg(q, "pais"), "uf": arg(q, "uf").upper(), "cidade": arg(q, "cidade"), "empresa": arg(q, "empresa"),
            "periodo": arg(q, "periodo"), "ordem": arg(q, "ordem") if arg(q, "ordem") in SORTS else "recentes"}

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
    if f["uf"] in taxonomy.BR_STATES:
        clauses.append("p.uf=?")
        params.append(f["uf"])
    if f["cidade"]:
        clauses.append("p.city_key=?")
        params.append(taxonomy.norm(f["cidade"]))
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

def facets(db, f, now):
    base = " WHERE status='open' AND last_seen>=?"
    p = [now - VISIBLE_WINDOW]
    out = {}
    for key, col in (("familia", "family"), ("nivel", "seniority"), ("modo", "remote")):
        out[key] = {r[0]: r[1] for r in db.execute(f"SELECT {col},count(*) FROM postings{base} AND {col}!='' GROUP BY {col}", p)}
    out["pais"] = {"br": db.execute(f"SELECT count(*) FROM postings{base} AND country='BR'", p).fetchone()[0],
                   "global": db.execute(f"SELECT count(*) FROM postings{base} AND remote='remote' AND country=''", p).fetchone()[0]}
    out["uf"] = {r[0]: r[1] for r in db.execute(f"SELECT uf,count(*) FROM postings{base} AND uf!='' GROUP BY uf", p)}
    out["cidades"] = []
    if f["uf"] in taxonomy.BR_STATES:
        out["cidades"] = [(r[0], r[1], r[2]) for r in db.execute(
            f"SELECT city_key,min(city),count(*) n FROM postings{base} AND uf=? AND city_key!='' GROUP BY city_key ORDER BY n DESC,2 LIMIT 80", [*p, f["uf"]])]
    out["total"] = db.execute(f"SELECT count(*) FROM postings{base}", p).fetchone()[0]
    out["companies"] = db.execute(f"SELECT count(DISTINCT company) FROM postings{base}", p).fetchone()[0]
    out["last"] = db.execute("SELECT max(last_ok) FROM ats_boards").fetchone()[0]
    out["new24"] = db.execute(f"SELECT count(*) FROM postings{base} AND baseline=0 AND first_seen>=?", [*p, time.time() - 86400]).fetchone()[0]
    return out

def link_ok(url):
    p = urlsplit(str(url))
    return p.scheme == "https" and bool(p.hostname) and not p.username

# ------------------------------------------------------------------ HTML
def shell(title, body, ctx=None, desc="Vagas de tecnologia verificadas direto nas fontes oficiais das empresas."):
    ctx = ctx or Ctx()
    if ctx.on and ctx.user:
        auth = ('<a href="/conta">Minha conta</a><form method="post" action="/sair" class="inline">'
                f'<input type="hidden" name="csrf" value="{esc(ctx.csrf)}"><button class="linklike">Sair</button></form>')
    elif ctx.on:
        auth = '<a href="/entrar">Entrar</a><a class="btn-small" href="/cadastro">Criar conta</a>'
    else:
        auth = ""
    brand = '<img class="logo" src="/brand.svg?v=' + CSS_VERSION + '" width="38" height="38" alt="">'
    return ('<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{esc(title)}</title><meta name="description" content="{esc(desc)}"><meta name="robots" content="index,follow">'
            '<link rel="stylesheet" href="/site.css?v=' + CSS_VERSION + '"><link rel="icon" type="image/svg+xml" href="/brand.svg?v=' + CSS_VERSION + '">'
            '<link rel="alternate" type="application/atom+xml" href="/feed.xml" title="Novas vagas"></head><body>'
            '<a class="skip" href="#conteudo">Pular para o conteúdo</a><header class="top"><div class="top-inner">'
            f'<a class="brand" href="/">{brand}<span>JobFinder<span class="brand-dot">.</span></span></a>'
            '<nav class="primary-nav" aria-label="Navegação principal"><a href="/">Vagas</a><a href="/empresas">Empresas</a><a href="/sobre">Como funciona</a><a href="/sobre-mim">Sobre o autor</a></nav>'
            f'<div class="auth">{auth}</div></div></header>'
            f'<main id="conteudo">{body}</main>'
            '<footer><div class="foot-brand"><a class="brand" href="/">' + brand + '<span>JobFinder<span class="brand-dot">.</span></span></a>'
            '<p>Vagas de tecnologia, direto da fonte. Confirme sempre a oportunidade no canal oficial.</p></div>'
            '<nav aria-label="Rodapé"><a href="/privacidade">Privacidade e termos</a><a href="/sobre-mim">Quem faz</a>'
            '<a href="https://github.com/wilsonsantaluz/JobFinder" rel="noopener noreferrer">GitHub</a></nav></footer></body></html>')

def qs(f, **over):
    data = {**f, **over}
    return urlencode({k: v for k, v in data.items() if v and not (k == "ordem" and v == "recentes")})

def options(f, key, labels, counts, all_label, title):
    opts = f'<option value="">{esc(all_label)}</option>'
    for value, label in labels.items():
        n = counts.get(value, 0)
        if n or f[key] == value:
            opts += f'<option value="{esc(value)}"{" selected" if f[key] == value else ""}>{esc(label)} ({n})</option>'
    return f'<label>{esc(title)}<select form="job-search" name="{key}">{opts}</select></label>'

def form(f, fc):
    country = '<option value="">Qualquer lugar</option>' + "".join(
        f'<option value="{v}"{" selected" if f["pais"] == v else ""}>{esc(l)}</option>'
        for v, l in (("br", f"Brasil ({fc['pais']['br']})"), ("br_global", "Brasil + remoto sem país"), ("global", f"Remoto sem país definido ({fc['pais']['global']})")))
    periods = '<option value="">Qualquer data</option>' + "".join(
        f'<option value="{v}"{" selected" if f["periodo"] == v else ""}>{l}</option>' for v, l in (("1", "Últimas 24 h"), ("7", "Últimos 7 dias"), ("30", "Últimos 30 dias")))
    uf_labels = {uf: f"{uf} — {name}" for uf, name in taxonomy.BR_STATES.items()}
    cities = '<option value="">' + ("Todas as cidades" if fc["cidades"] else "Escolha um estado e busque") + "</option>" + "".join(
        f'<option value="{esc(key)}"{" selected" if taxonomy.norm(f["cidade"]) == key else ""}>{esc(name)} ({n})</option>' for key, name, n in fc["cidades"])
    fields = (options(f, "familia", taxonomy.FAMILY_LABELS, fc["familia"], "Todas as áreas", "Área de atuação") +
              options(f, "nivel", taxonomy.SENIORITY_LABELS, fc["nivel"], "Todos os níveis", "Senioridade") +
              options(f, "modo", taxonomy.REMOTE_LABELS, fc["modo"], "Todas as modalidades", "Modalidade") +
              f'<label>Local<select form="job-search" name="pais">{country}</select></label>' +
              options(f, "uf", uf_labels, fc["uf"], "Todos os estados", "Estado") +
              f'<label>Cidade<select form="job-search" name="cidade">{cities}</select></label>' +
              f'<label>Publicada<select form="job-search" name="periodo">{periods}</select></label>')
    hidden = f'<input type="hidden" name="empresa" value="{esc(f["empresa"])}">' if f["empresa"] else ""
    searchbar = (f'<form class="search hero-search" id="job-search" method="get" action="/"><div class="bar">'
                 f'{icon("search")}<input type="search" name="q" value="{esc(f["q"])}" '
                 'placeholder="Cargo, tecnologia, empresa ou cidade" aria-label="Buscar vagas">'
                 '<button>Buscar vagas</button></div>' + hidden + '</form>')
    sidebar = (f'<details class="filters" open><summary>{icon("filter")}<span>Filtros</span></summary>'
               f'<div class="filter-fields">{fields}<p class="small co">Para ver as cidades de um estado, selecione o estado e aplique.</p>'
               '<button form="job-search" class="filter-apply">Aplicar filtros</button><a class="clear" href="/">Limpar filtros</a></div></details>')
    ordering = ('<label class="sort">Ordenar por <select form="job-search" name="ordem"><option value="recentes">Mais recentes</option>'
                f'<option value="empresa"{" selected" if f["ordem"] == "empresa" else ""}>Empresa (A–Z)</option></select></label>'
                '<button form="job-search" class="ghost sort-apply">Aplicar</button>')
    return searchbar, sidebar, ordering

def place(row):
    if row["city"]:
        return f'{row["city"]}{" – " + row["uf"] if row["uf"] else ""}'
    return row["location"] or "Local não informado"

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

def card(row, now, seen=None, ncom=None):
    new = ""
    if not row["baseline"] and now - row["first_seen"] < 172800:
        new = '<span class="badge-new">Nova</span>'
    when = f"Publicada {day(row['posted_at'])}" if row["posted_at"] else f"Vista pela 1ª vez {ago(row['first_seen'], now)}"
    visited = '<span class="badge-seen">Você já viu</span>' if seen and row["id"] in seen else ""
    talk = f'<span class="badge-seen">{ncom[row["id"]]} 💬</span>' if ncom and ncom.get(row["id"]) else ""
    return (f'<article class="job">{company_mark(row["company"])}<div class="main"><h2><a href="/vaga/{row["id"]}">{esc(row["title"])}</a>{new}{visited}{talk}</h2>'
            f'<p class="co"><a href="/?{esc(urlencode({"empresa": row["company"]}))}">{esc(row["company"])}</a>'
            f'<span> · {esc(place(row))}</span></p><div class="chips">{chips(row)}</div></div>'
            f'<div class="side"><span>{esc(when)}</span><span class="fresh">{icon("check")} Verificada {esc(ago(row["last_seen"], now))}</span><a class="job-link" href="/vaga/{row["id"]}">Ver oportunidade {icon("arrow")}</a></div></article>')

def pager(f, page, total, base="/"):
    pages = max(1, -(-total // PAGE_SIZE))
    links = []
    if page > 1:
        links.append(f'<a href="{base}?{esc(qs(f, page=page - 1))}">← Anterior</a>')
    links.append(f"<span>Página {page} de {pages}</span>")
    if page < pages:
        links.append(f'<a href="{base}?{esc(qs(f, page=page + 1))}">Próxima →</a>')
    return '<nav class="pager">' + "".join(links) + "</nav>"

def page_number(q):
    try:
        return max(1, min(400, int(arg(q, "page", "1"))))
    except ValueError:
        return 1

def page_home(db, q, now, ctx):
    f = filters_from(q)
    page = page_number(q)
    fc = facets(db, f, now)
    rows, total = search(db, f, page, now)
    seen = ctx.accounts.seen_ids(ctx.user["id"], [r["id"] for r in rows]) if ctx.on and ctx.user else set()
    ncom = ctx.accounts.comment_counts([r["id"] for r in rows]) if ctx.on and rows else {}
    searchbar, sidebar, ordering = form(f, fc)
    stats = '<div class="metrics">' + metric("briefcase", fc["total"], "vagas abertas") + metric("building", fc["companies"], "empresas") + metric("clock", fc["new24"], "novas nas últimas 24 h") + '</div>'
    active = []
    values = {"familia": taxonomy.FAMILY_LABELS, "nivel": taxonomy.SENIORITY_LABELS, "modo": taxonomy.REMOTE_LABELS,
              "pais": {"br": "Brasil", "global": "Remoto global", "br_global": "Brasil + remoto global"},
              "periodo": {"1": "24 horas", "7": "7 dias", "30": "30 dias"}}
    for key, value in f.items():
        if value and key not in ("ordem", "q"):
            label = values.get(key, {}).get(value, value)
            active.append(f'<a class="active-filter" href="/?{esc(qs(f, **{key: ""}, **({"cidade": ""} if key == "uf" else {})))}" aria-label="Remover filtro {esc(label)}">{esc(label)} <span aria-hidden="true">×</span></a>')
    active_html = '<div class="active-filters">' + "".join(active) + '</div>' if active else ""
    overview = ('<details class="hero-overview"><summary>'
                '<span class="hero-title">Encontre sua próxima <span>oportunidade.</span></span>'
                f'<span class="hero-summary-stats"><strong>{fc["total"]}</strong> vagas abertas · <strong>{fc["companies"]}</strong> empresas</span>'
                '<span class="hero-expand">Visão geral</span></summary><div class="hero-overview-body">'
                '<p class="hero-copy">Vagas de tecnologia, direto das fontes oficiais das empresas.</p>'
                f'<div class="hero-status">{stats}<p class="fresh hero-fresh">{icon("check")} Fontes verificadas {esc(ago(fc["last"], now))}</p></div></div></details>')
    body = ('<section class="hero" aria-label="Busca de vagas"><div class="hero-inner"><h1 class="sr-only">Buscar vagas de tecnologia</h1>'
            + overview + searchbar + '</div></section>'
            '<div class="explore"><aside class="sidebar" aria-label="Filtros de vagas">' + sidebar + '</aside><section class="results" aria-label="Resultados da busca">'
            f'<div class="results-heading"><div><h2>Explore as vagas</h2><p class="count">{total} resultado{"s" if total != 1 else ""}</p></div>'
            f'<div class="sorting">{ordering}</div></div>{active_html}')
    body += "".join(card(r, now, seen, ncom) for r in rows) if rows else '<div class="empty">Nenhuma vaga com esses filtros. Tente menos termos ou outra área. <a href="/">Limpar busca</a></div>'
    body += pager(f, page, total) if total > PAGE_SIZE else ""
    body += "</section></div>"
    return 200, "text/html; charset=utf-8", shell("JobFinder — Vagas de tecnologia", body, ctx)

def post_form(action, csrf, inner, cls="form"):
    return f'<form method="post" action="{esc(action)}" class="{cls}"><input type="hidden" name="csrf" value="{esc(csrf)}">{inner}</form>'

def job_user_box(row, ctx, visit):
    if not ctx.on:
        return ""
    if not ctx.user:
        return ('<aside class="userbox"><strong>Guarde seu histórico.</strong> <a href="/cadastro">Crie uma conta gratuita</a> ou '
                f'<a href="/entrar?next={esc("/vaga/" + str(row["id"]))}">entre</a> para lembrar das vagas que você já viu.</aside>')
    seen = f'Você viu esta vaga em {day(visit["first_view"])}' if visit else ""
    opened = f' · abriu no site da empresa em {day(visit["clicked_at"])}' if visit and visit["clicked_at"] else ""
    if visit and visit["applied_at"]:
        toggle = post_form(f'/vaga/{row["id"]}/candidatura', ctx.csrf, '<input type="hidden" name="marcar" value="0"><button class="ghost">Desmarcar candidatura</button>', "inline")
        state = f'<span class="ok">✔ Você marcou que se candidatou em {esc(day(visit["applied_at"]))}</span>'
    else:
        toggle = post_form(f'/vaga/{row["id"]}/candidatura', ctx.csrf, '<input type="hidden" name="marcar" value="1"><button class="ghost">Marquei que me candidatei</button>', "inline")
        state = ""
    return f'<aside class="userbox"><span>{esc(seen + opened)}</span> {state} {toggle}</aside>'

def comments_section(row, ctx):
    if not ctx.on:
        return ""
    items = ""
    for c in ctx.accounts.comments_for(row["id"]):
        mine = ctx.user and ctx.user["id"] == c["user_id"]
        if mine:
            act = post_form(f'/comentario/{c["id"]}/excluir', ctx.csrf, f'<input type="hidden" name="next" value="{esc("/vaga/" + str(row["id"]) + "#comentarios")}"><button class="linklike">Excluir</button>', "inline")
        elif ctx.user:
            act = post_form(f'/comentario/{c["id"]}/denunciar', ctx.csrf, f'<input type="hidden" name="next" value="{esc("/vaga/" + str(row["id"]) + "#comentarios")}"><button class="linklike">Denunciar</button>', "inline")
        else:
            act = ""
        items += (f'<article class="comment"><header><strong>{esc(c["nickname"])}</strong> <span>{esc(ago(c["created_at"], time.time()))}</span> {act}</header>'
                  f'<p>{esc(c["body"])}</p></article>')
    if not items:
        items = '<p class="co">Ninguém comentou ainda. Já passou por este processo seletivo? Conte como foi.</p>'
    if not ctx.user:
        compose = f'<p class="userbox"><a href="/entrar?next={esc("/vaga/" + str(row["id"]))}">Entre</a> ou <a href="/cadastro">crie uma conta</a> para comentar.</p>'
    elif not ctx.user.get("nickname"):
        compose = '<p class="userbox">Para comentar, defina um apelido público em <a href="/conta">Minha conta</a>. Seu e-mail nunca aparece.</p>'
    elif ctx.user.get("banned"):
        compose = ""
    else:
        compose = post_form(f'/vaga/{row["id"]}/comentar', ctx.csrf,
                            f'<label>Seu comentário, como <strong>{esc(ctx.user["nickname"])}</strong><textarea name="body" required minlength="{acc.COMMENT_MIN}" maxlength="{acc.COMMENT_MAX}" rows="4" '
                            'placeholder="Experiência com a empresa ou o processo seletivo. Sem links, e-mails ou telefones."></textarea></label><button>Publicar comentário</button>')
    return f'<section class="comments" id="comentarios"><h2>Comentários</h2>{items}{compose}<p class="co small">Comentários são opiniões de usuários, não do JobFinder. Respeite as regras em <a href="/privacidade">Privacidade e termos</a>.</p></section>'

def page_job(db, job_id, now, ctx, visit=None, error=""):
    row = db.execute("SELECT p.* FROM postings p WHERE p.id=?", (job_id,)).fetchone()
    if row is None:
        return 404, "text/html; charset=utf-8", shell("Vaga não encontrada", '<div class="empty">Vaga não encontrada.</div>', ctx)
    closed = row["status"] != "open"
    apply = (f'<a class="cta" href="/ir/{row["id"]}" rel="nofollow noopener noreferrer" target="_blank">Ver vaga no site da empresa ↗</a>' if link_ok(row["url"]) else "")
    notice = ('<p class="warn">Esta vaga não aparece mais na listagem oficial da empresa'
              + (f' (desde {day(row["closed_at"])})' if row["closed_at"] else "") + ". Provavelmente foi encerrada.</p>") if closed else ""
    desc = f'<section class="desc"><h2>Resumo do anúncio</h2><p>{esc(row["description"])}</p></section>' if row["description"] else ""
    body = (f'<a class="back" href="/">← Voltar para as vagas</a><article class="detail"><div class="detail-heading">{company_mark(row["company"])}<div><h1>{esc(row["title"])}</h1>'
            f'<p class="co"><a href="/?{esc(urlencode({"empresa": row["company"]}))}">{esc(row["company"])}</a> · {esc(place(row))}</p>'
            f'<div class="chips">{chips(row)}</div></div></div>{notice}{apply}{job_user_box(row, ctx, visit)}{desc}'
            f'<dl class="meta"><dt>Publicada</dt><dd>{esc(day(row["posted_at"]) if row["posted_at"] else "não informado pela fonte")}</dd>'
            f'<dt>Vista pela 1ª vez</dt><dd>{esc(day(row["first_seen"]))}</dd><dt>Última verificação na fonte</dt><dd>{esc(ago(row["last_seen"], now))}</dd>'
            f'<dt>Fonte</dt><dd>{esc(row["ats"].title())}</dd></dl></article>{msg(error)}{comments_section(row, ctx)}')
    return 200, "text/html; charset=utf-8", shell(f'{row["title"]} — {row["company"]}', body, ctx, desc=f'{row["title"]} em {row["company"]} ({row["location"]})')

def page_companies(db, q, now, ctx):
    term = taxonomy.norm(arg(q, "q"))
    rows = db.execute("""SELECT company,count(*) n,max(COALESCE(posted_at,first_seen)) latest FROM postings
        WHERE status='open' AND last_seen>=? AND (?='' OR lower(company) LIKE ?) GROUP BY company ORDER BY n DESC,company LIMIT 400""",
        (now - VISIBLE_WINDOW, term, "%" + term.replace("%", "").replace("_", "") + "%")).fetchall()
    body = ('<section class="page-intro"><h1>Empresas com vagas abertas</h1><p>Explore os empregadores acompanhados pelo JobFinder e encontre suas oportunidades.</p></section><form class="search company-search" method="get" action="/empresas"><div class="bar">'
            f'{icon("search")}<input type="search" name="q" value="{esc(arg(q, "q"))}" placeholder="Filtrar empresas" aria-label="Filtrar empresas"><button>Filtrar</button></div></form><div class="companies">')
    body += "".join(f'<a class="co-card" href="/?{esc(urlencode({"empresa": r["company"]}))}">{company_mark(r["company"])}<strong>{esc(r["company"])}</strong>'
                    f'<span>{r["n"]} vaga{"s" if r["n"] != 1 else ""} · última {esc(ago(r["latest"], now))}</span><span class="job-link">Explorar vagas {icon("arrow")}</span></a>' for r in rows)
    if not rows:
        body += '<div class="empty">Nenhuma empresa encontrada. <a href="/empresas">Limpar pesquisa</a></div>'
    return 200, "text/html; charset=utf-8", shell("Empresas — JobFinder", body + "</div>", ctx)

ABOUT = """<h1>Como funciona</h1>
<p>O JobFinder lê periodicamente as <strong>páginas de carreira e as APIs públicas</strong> das empresas (Greenhouse, Lever, Ashby, Workable,
SmartRecruiters, Recruitee e Gupy) e guarda apenas vagas de <strong>tecnologia</strong>: desenvolvimento, dados, IA, DevOps/SRE, segurança, QA,
arquitetura e liderança técnica. É gratuito e independente: não vende análise de currículo nem intermedia candidaturas.</p>
<h2>Frescor das vagas</h2>
<ul><li>Cada fonte é relida a cada <strong>6 horas</strong>. Cada vaga mostra quando foi verificada pela última vez.</li>
<li>Uma vaga some da busca quando deixa de aparecer na listagem oficial da empresa. Falhas de rede <em>não</em> encerram vagas.</li>
<li>Vagas não confirmadas há mais de 3 dias deixam de ser exibidas.</li>
<li>O selo <strong>Nova</strong> indica vagas que surgiram depois da primeira leitura da empresa.</li></ul>
<h2>Limites</h2>
<p>Estar na listagem não garante que a empresa ainda esteja contratando. Datas de publicação dependem da fonte; quando ausentes, mostramos a primeira vez que vimos a vaga.
Você se candidata sempre no site da empresa; o JobFinder <strong>não sabe</strong> se você se inscreveu — essa marcação é sua.
Respeitamos robots.txt e limites de acesso de cada site.</p>
<p><a href="/feed.xml">Feed de novas vagas (Atom)</a> · <a href="/api/vagas">API JSON</a></p>"""

PRIVACY = """<h1>Privacidade e termos</h1>
<p><strong>Navegar e buscar não exige conta nem cookies.</strong> Criar conta é opcional e serve apenas para guardar seu histórico de vagas.</p>
<h2>Dados que guardamos (somente se você criar conta)</h2>
<ul><li><strong>E-mail</strong>, usado só para identificar a conta (não enviamos e-mails).</li>
<li><strong>Senha</strong>, guardada apenas como hash (scrypt); nunca em texto.</li>
<li><strong>Código de recuperação</strong>, guardado apenas como hash.</li>
<li><strong>Histórico</strong>: vagas que você abriu aqui, se abriu o site da empresa e se marcou "me candidatei" (marcação sua), com datas.</li>
<li><strong>Apelido público e comentários</strong>: o apelido e o texto dos comentários que você publica são públicos. Seu e-mail nunca é exibido. Ao excluir a conta, seus comentários são apagados.</li>
<li><strong>Verificação anti-robô</strong>: no cadastro usamos o Cloudflare Turnstile, que processa dados técnicos do seu navegador para distinguir pessoas de robôs.</li>
<li><strong>Cookie de sessão</strong> estritamente necessário para manter você logado (30 dias). Não usamos cookies de publicidade ou análise.</li></ul>
<h2>Contato do operador</h2>
<p>Dúvidas, pedidos de remoção de comentário ou de dados: <!--email_off--><a href="mailto:wilsonluzdev@gmail.com">wilsonluzdev@gmail.com</a><!--/email_off-->. Mensagens enviadas pelo formulário de contato chegam por e-mail ao operador; o site não guarda o conteúdo delas.</p>
<h2>Seus direitos (LGPD)</h2>
<ul><li><strong>Acesso e portabilidade:</strong> em "Minha conta" você baixa todos os seus dados em JSON.</li>
<li><strong>Exclusão:</strong> em "Minha conta" você apaga a conta e todo o histórico imediatamente e de forma definitiva.</li>
<li>Não vendemos nem compartilhamos seus dados com terceiros.</li></ul>
<h2>Termos</h2>
<ul><li>O serviço é gratuito e fornecido como está, sem garantia de disponibilidade das vagas.</li>
<li>As vagas pertencem às empresas que as publicaram; o JobFinder apenas indica o link oficial.</li>
<li><strong>Comentários:</strong> sem links, e-mails ou telefones, sem ofensas, assédio ou dados de terceiros. Comentários denunciados por várias pessoas são ocultados automaticamente e podem ser removidos, e contas abusivas podem ser bloqueadas.</li>
<li>O e-mail não é verificado. Guarde seu código de recuperação: sem ele, não há como recuperar a senha.</li></ul>"""

def page_about_me(ctx, error="", ok=False, values=None, can_mail=False):
    v = values or {}
    if can_mail and ctx.on:
        form_html = (post_form("/contato", ctx.csrf,
                               field("name", "Seu nome", "text", v.get("name", ""), 'required minlength="2" maxlength="80" autocomplete="name"') +
                               field("email", "Seu e-mail (para eu responder)", "email", v.get("email", ""), 'required maxlength="254" autocomplete="email"') +
                               f'<label>Mensagem<textarea name="message" required minlength="10" maxlength="2000" rows="6">{esc(v.get("message", ""))}</textarea></label>'
                               '<div class="hp" aria-hidden="true"><label>Não preencha<input type="text" name="website" tabindex="-1" autocomplete="off"></label></div>'
                               + turnstile_widget(ctx) + '<button>Enviar mensagem</button>', "form"))
    else:
        form_html = ""
    status = msg("Mensagem enviada! Responderei por e-mail assim que possível.", "ok") if ok else msg(error)
    body = ('<article class="prose about"><div class="who"><img src="/wilson.jpg" width="160" height="160" alt="Foto de Wilson Santa Luz" class="avatar">'
            '<div><p class="author-kicker">Criador do JobFinder</p><h1>Wilson Santa Luz</h1><p class="author-role">Senior Software Engineer · Full Stack · Arquitetura de Software</p>'
            '<div class="author-links"><a class="cta" href="https://wrluz.com/" rel="noopener noreferrer">Portfólio profissional</a>'
            '<a class="secondary-link" href="https://github.com/wilsonsantaluz" rel="noopener noreferrer">GitHub</a></div></div></div>'
            '<section class="author-story"><h2>Engenharia de ponta a ponta</h2><p>Atuo no desenvolvimento e na modernização de sistemas, da arquitetura e dos dados à experiência do usuário. '
            'O JobFinder nasceu de uma necessidade real: tornar a descoberta de vagas de tecnologia mais simples e transparente, acompanhando diretamente os canais oficiais das empresas.</p>'
            '<div class="skills">' + "".join(f'<span class="chip">{skill}</span>' for skill in ("Python", "C# / .NET", "Java", "React", "Data Engineering", "Cloud", "CI/CD")) + '</div></section>'
            '<section class="author-story"><h2>Um projeto em evolução</h2><p>O JobFinder é independente e gratuito. Sugestões, correções e novas empresas são bem-vindas. '
            'Se quiser conversar sobre projetos, oportunidades ou contribuir com o código, entre em contato.</p>'
            f'<p><strong>Contato:</strong> {EMAIL_LINK}</p><p><a href="https://github.com/wilsonsantaluz/JobFinder" rel="noopener noreferrer">Código-fonte do JobFinder {icon("external")}</a></p></section>'
            f'{"<section class=contact><h2>Enviar uma mensagem</h2>" + status + form_html + "</section>" if form_html else ""}</article>')
    extra = {"_csp": TURNSTILE_CSP} if (ctx.sitekey and form_html) else {}
    return (400 if error else 200, "text/html; charset=utf-8",
            shell("Sobre o autor — JobFinder", body, ctx, desc="Quem faz o JobFinder, uma busca gratuita e independente de vagas de tecnologia."), extra)

def page_static(title, content, ctx):
    return 200, "text/html; charset=utf-8", shell(title, '<article class="prose">' + content + "</article>", ctx)

def msg(text, kind="error"):
    return f'<!--email_off--><p class="msg {kind}" role="{"alert" if kind == "error" else "status"}">{esc(text)}</p><!--/email_off-->' if text else ""

def field(name, label, kind="text", value="", extra=""):
    return f'<label>{esc(label)}<input type="{kind}" name="{name}" value="{esc(value)}" {extra}></label>'

def turnstile_widget(ctx):
    return ('<div class="cf-turnstile" data-sitekey="' + esc(ctx.sitekey) + '"></div><script src="https://challenges.cloudflare.com/turnstile/v0/api.js" async defer></script>') if ctx.sitekey else ""

def page_register(ctx, error="", email="", nxt="/", nickname=""):
    inner = (field("email", "E-mail", "email", email, 'required maxlength="254" autocomplete="email"') +
             field("password", f"Senha (mínimo {acc.MIN_PASSWORD} caracteres)", "password", "", f'required minlength="{acc.MIN_PASSWORD}" maxlength="{acc.MAX_PASSWORD}" autocomplete="new-password"') +
             field("nickname", "Apelido público (aparece nos seus comentários; nunca seu e-mail)", "text", nickname, 'required minlength="3" maxlength="24" autocomplete="nickname"') +
             turnstile_widget(ctx) +
             '<label class="check"><input type="checkbox" name="aceito" value="1" required> <span>Li e aceito a <a href="/privacidade" target="_blank">política de privacidade e os termos</a>.</span></label>'
             f'<input type="hidden" name="next" value="{esc(nxt)}"><button>Criar conta gratuita</button>')
    body = (f'<article class="prose narrow"><h1>Criar conta</h1><p>Grátis e sem e-mail de confirmação. Você ganha um <strong>histórico das vagas que viu</strong> '
            f'e pode marcar onde se candidatou.</p>{msg(error)}{post_form("/cadastro", ctx.csrf, inner)}'
            '<p class="alt">Já tem conta? <a href="/entrar">Entrar</a></p></article>')
    return (200 if not error else 400, "text/html; charset=utf-8", shell("Criar conta — JobFinder", body, ctx),
            {"_csp": TURNSTILE_CSP} if ctx.sitekey else {})

def page_login(ctx, error="", email="", nxt="/", status=200):
    inner = (field("email", "E-mail", "email", email, 'required autocomplete="email"') +
             field("password", "Senha", "password", "", 'required autocomplete="current-password"') +
             f'<input type="hidden" name="next" value="{esc(nxt)}"><button>Entrar</button>')
    body = (f'<article class="prose narrow"><h1>Entrar</h1>{msg(error)}{post_form("/entrar", ctx.csrf, inner)}'
            '<p class="alt">Primeira vez? <a href="/cadastro">Criar conta</a> · <a href="/recuperar">Esqueci a senha</a></p></article>')
    return status, "text/html; charset=utf-8", shell("Entrar — JobFinder", body, ctx)

def page_recover(ctx, error="", email=""):
    inner = (field("email", "E-mail", "email", email, 'required autocomplete="email"') +
             field("code", "Código de recuperação", "text", "", 'required autocomplete="off" placeholder="XXXXXX-XXXXXX-XXXXXX-XXXXXX"') +
             field("password", f"Nova senha (mínimo {acc.MIN_PASSWORD} caracteres)", "password", "", f'required minlength="{acc.MIN_PASSWORD}" maxlength="{acc.MAX_PASSWORD}" autocomplete="new-password"') +
             "<button>Redefinir senha</button>")
    body = (f'<article class="prose narrow"><h1>Recuperar acesso</h1><p>Como não enviamos e-mails, a recuperação usa o <strong>código</strong> '
            f'mostrado quando você criou a conta.</p>{msg(error)}{post_form("/recuperar", ctx.csrf, inner)}</article>')
    return 200 if not error else 400, "text/html; charset=utf-8", shell("Recuperar acesso — JobFinder", body, ctx)

def page_recovery_code(ctx, code, headline):
    body = (f'<article class="prose narrow"><h1>{esc(headline)}</h1><p><strong>Guarde este código agora.</strong> Ele é a única forma de recuperar a senha '
            'e <strong>não será mostrado de novo</strong>.</p>'
            f'<p class="code">{esc(code)}</p><p><a class="cta" href="/">Começar a buscar vagas</a></p></article>')
    return 200, "text/html; charset=utf-8", shell(headline, body, ctx)

def page_account(db, ctx, q, now, notice=""):
    only = arg(q, "aba") == "candidaturas"
    page = page_number(q)
    rows, total = ctx.accounts.history(ctx.user["id"], only, PAGE_SIZE, (page - 1) * PAGE_SIZE)
    live = {}
    if rows:
        marks = ",".join("?" for _ in rows)
        live = {r["id"]: r for r in db.execute(f"SELECT id,status,last_seen FROM postings WHERE id IN ({marks})", [r["posting_id"] for r in rows])}
    counts = ctx.accounts.counts(ctx.user["id"])
    tabs = (f'<nav class="tabs"><a href="/conta"{" class=active" if not only else ""}>Histórico ({counts["viewed"]})</a>'
            f'<a href="/conta?aba=candidaturas"{" class=active" if only else ""}>Candidaturas marcadas ({counts["applied"]})</a></nav>')
    items = ""
    for r in rows:
        job = live.get(r["posting_id"])
        status = ('<span class="chip remote-remote">Ainda aberta</span>' if job and job["status"] == "open" and now - job["last_seen"] < VISIBLE_WINDOW
                  else '<span class="chip">Provavelmente encerrada</span>' if job else '<span class="chip">Não está mais no catálogo</span>')
        flags = []
        if r["clicked_at"]:
            flags.append("abriu no site da empresa")
        if r["applied_at"]:
            flags.append(f"candidatura marcada em {day(r['applied_at'])}")
        detail = f"{r['views']}× visto" + ("; " + ", ".join(flags) if flags else "")
        title = f'<a href="/vaga/{r["posting_id"]}">{esc(r["title"])}</a>' if job else esc(r["title"])
        items += (f'<article class="job">{company_mark(r["company"])}<div class="main"><h2>{title}</h2><p class="co">{esc(r["company"])}<span> · {esc(r["location"])}</span></p>'
                  f'<div class="chips">{status}</div></div><div class="side"><span>Visto {esc(ago(r["last_view"], now))}</span>'
                  f'<span>{esc(detail)}</span></div></article>')
    if not rows:
        items = '<div class="empty">Nada por aqui ainda. As vagas que você abrir aparecem neste histórico.</div>'
    danger = post_form("/conta/excluir", ctx.csrf, field("password", "Confirme sua senha para excluir a conta", "password", "", 'required autocomplete="current-password"') +
                       '<button class="danger">Excluir minha conta e todo o histórico</button>')
    nick = post_form("/conta/apelido", ctx.csrf, field("nickname", "Apelido público (usado nos comentários)", "text", ctx.user.get("nickname", ""), 'required minlength="3" maxlength="24"') + '<button class="ghost">Salvar apelido</button>')
    body = (f'<section class="page-intro account-intro"><h1>Minha conta</h1><p class="co">{esc(ctx.user["email"])}</p><div class="metrics">{metric("briefcase", counts["viewed"], "vagas vistas")}{metric("check", counts["applied"], "candidaturas marcadas")}</div></section>{msg(notice)}<details{"" if ctx.user.get("nickname") else " open"}><summary>Apelido: {esc(ctx.user.get("nickname") or "não definido")}</summary>{nick}</details>{tabs}{items}'
            + (pager({"aba": "candidaturas"} if only else {}, page, total, "/conta") if total > PAGE_SIZE else "")
            + '<section class="prose"><h2>Seus dados</h2><p><a href="/conta/exportar">Baixar meus dados (JSON)</a></p>'
            + f'<details><summary>Excluir conta</summary>{danger}</details></section>')
    return 200, "text/html; charset=utf-8", shell("Minha conta — JobFinder", body, ctx)

def api_jobs(db, q, now):
    f = filters_from(q)
    page = page_number(q)
    rows, total = search(db, f, page, now, size=50)
    items = [{"id": r["id"], "title": r["title"], "company": r["company"], "location": r["location"], "city": r["city"], "uf": r["uf"],
              "country": r["country"], "remote": r["remote"], "family": r["family"], "seniority": r["seniority"],
              "tags": [t for t in r["tags"].split(",") if t], "url": r["url"], "posted_at": r["posted_at"],
              "first_seen": r["first_seen"], "last_seen": r["last_seen"],
              "is_new": (not r["baseline"]) and now - r["first_seen"] < 172800} for r in rows]
    return 200, "application/json; charset=utf-8", json.dumps({"total": total, "page": page, "page_size": 50, "items": items}, ensure_ascii=False)

def feed(db, q, now):
    f = {**filters_from(q), "ordem": "recentes"}
    rows, _ = search(db, f, 1, now, size=50)
    stamp = lambda t: datetime.fromtimestamp(t or now, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    entries = "".join(
        f'<entry><id>urn:jobfinder:{r["id"]}</id><title>{esc(r["title"])} — {esc(r["company"])}</title>'
        f'<link href="{esc(r["url"])}"/><updated>{stamp(r["first_seen"])}</updated>'
        f'<summary>{esc(place(r))} · {esc(taxonomy.FAMILY_LABELS.get(r["family"], ""))}</summary></entry>' for r in rows if link_ok(r["url"]))
    xml = ('<?xml version="1.0" encoding="utf-8"?><feed xmlns="http://www.w3.org/2005/Atom"><title>JobFinder — novas vagas</title>'
           f'<id>urn:jobfinder:feed</id><updated>{stamp(now)}</updated>{entries}</feed>')
    return 200, "application/atom+xml; charset=utf-8", xml

# --------------------------------------------------------------- limites e cache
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

# ------------------------------------------------------------------ roteamento
def resp(status, ctype, body, headers=None):
    return status, ctype, body, headers or {}

def redirect(location, status=303, headers=None):
    return resp(status, "text/plain; charset=utf-8", "", {"Location": location, **(headers or {})})

def robots():
    return (200, "text/plain; charset=utf-8", "User-agent: *\nAllow: /\nDisallow: /ir/\nDisallow: /conta\nDisallow: /cadastro\nDisallow: /entrar\nDisallow: /recuperar\n"
            "Disallow: /api/\nDisallow: /comentario/\nSitemap: " + PUBLIC_URL + "/sitemap.xml\n")

def sitemap(db, now):
    urls = [(PUBLIC_URL + p, None) for p in ("/", "/empresas", "/sobre", "/sobre-mim", "/privacidade")]
    for r in db.execute("SELECT id,last_seen FROM postings WHERE status='open' AND last_seen>=? ORDER BY last_seen DESC LIMIT 20000", (now - VISIBLE_WINDOW,)):
        urls.append((f"{PUBLIC_URL}/vaga/{r['id']}", r["last_seen"]))
    items = "".join(f"<url><loc>{esc(u)}</loc>" + (f"<lastmod>{datetime.fromtimestamp(m, timezone.utc).strftime('%Y-%m-%d')}</lastmod>" if m else "") + "</url>" for u, m in urls)
    return 200, "application/xml; charset=utf-8", '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + items + "</urlset>"

def route_get(db, path, query, now, ctx):
    if path == "/robots.txt":
        return robots()
    if path == "/sitemap.xml":
        return sitemap(db, now)
    if path == "/sobre-mim":
        return page_about_me(ctx, can_mail=ctx.mail)
    if path == "/":
        return page_home(db, query, now, ctx)
    if path.startswith("/vaga/"):
        tail = path[6:]
        if not (tail.isdigit() and len(tail) < 12):
            return 404, "text/plain; charset=utf-8", "Not found"
        visit = None
        if ctx.on and ctx.user:
            row = db.execute("SELECT id,title,company,location,url FROM postings WHERE id=?", (int(tail),)).fetchone()
            if row:
                ctx.accounts.record_view(ctx.user["id"], dict(row))
                visit = ctx.accounts.visit(ctx.user["id"], int(tail))
        return page_job(db, int(tail), now, ctx, visit)
    if path.startswith("/ir/"):
        tail = path[4:]
        row = db.execute("SELECT id,title,company,location,url FROM postings WHERE id=?", (int(tail),)).fetchone() if tail.isdigit() and len(tail) < 12 else None
        if row is None or not link_ok(row["url"]):
            return 404, "text/plain; charset=utf-8", "Not found"
        if ctx.on and ctx.user:
            ctx.accounts.record_click(ctx.user["id"], dict(row))
        return redirect(row["url"], 302)
    if path == "/empresas":
        return page_companies(db, query, now, ctx)
    if path == "/sobre":
        return page_static("Como funciona — JobFinder", ABOUT, ctx)
    if path == "/privacidade":
        return page_static("Privacidade e termos — JobFinder", PRIVACY, ctx)
    if path == "/api/vagas":
        return api_jobs(db, query, now)
    if path == "/feed.xml":
        return feed(db, query, now)
    if ctx.on:
        nxt = safe_next(arg(query, "next"))
        if path in ("/cadastro", "/entrar", "/recuperar") and ctx.user:
            return redirect("/conta")
        if path == "/cadastro":
            return page_register(ctx, nxt=nxt)
        if path == "/entrar":
            return page_login(ctx, nxt=nxt)
        if path == "/recuperar":
            return page_recover(ctx)
        if path in ("/conta", "/conta/exportar"):
            if not ctx.user:
                return redirect("/entrar?" + urlencode({"next": path}))
            if path == "/conta":
                return page_account(db, ctx, query, now)
            data = json.dumps(ctx.accounts.export(ctx.user["id"]), ensure_ascii=False, indent=1)
            return resp(200, "application/json; charset=utf-8", data, {"Content-Disposition": 'attachment; filename="meus-dados-jobfinder.json"'})
    return 404, "text/plain; charset=utf-8", "Not found"

def handler(db_path, trust_proxy=False, per_minute=120, users_db=None, secure_cookies=True, register_per_hour=10, turnstile=None, verify=None, mail=None, sender=None):
    verify = verify or turnstile_verify
    sender = sender or mailer.send
    contact_ip, contact_all = acc.SlidingLimiter(3, 3600), acc.SlidingLimiter(30, 86400)
    limiter, cache = Limiter(per_minute), Cache()
    accounts = acc.Accounts(users_db, register_per_hour=register_per_hour) if users_db else None

    class Handler(BaseHTTPRequestHandler):
        server_version = "JobFinder"
        timeout = IDLE_TIMEOUT

        def client_ip(self):
            if trust_proxy:
                return (self.headers.get("CF-Connecting-IP") or self.headers.get("X-Forwarded-For", "").split(",")[0].strip()
                        or self.client_address[0])
            return self.client_address[0]

        def send(self, status, ctype, body, head=False, extra=None, csp=None):
            data = body if isinstance(body, bytes) else body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            # no-referrer pode produzir Origin: null em POST de formulários do navegador.
            # same-origin preserva a origem nos POSTs internos e não divulga referer fora do site.
            self.send_header("Referrer-Policy", "same-origin")
            self.send_header("Content-Security-Policy", csp or "default-src 'none'; img-src 'self'; style-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
            self.send_header("Vary", "Cookie")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if not head:
                self.wfile.write(data)

        def token(self):
            raw = self.headers.get("Cookie", "")
            if COOKIE not in raw:
                return ""
            try:
                jar = SimpleCookie()
                jar.load(raw)
                return jar[COOKIE].value if COOKIE in jar else ""
            except Exception:
                return ""

        def context(self):
            token = self.token()
            user = accounts.user_for(token) if accounts and token else None
            return Ctx(accounts, token if user else "", user, turnstile["sitekey"] if turnstile else "", bool(mail)), bool(token)

        def cookie(self, token, clear=False):
            base = f"{COOKIE}={'' if clear else token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={0 if clear else acc.SESSION_DAYS * 86400}"
            return {"Set-Cookie": base + ("; Secure" if secure_cookies else "")}

        def reply(self, result, head, private):
            status, ctype, body = result[:3]
            extra = dict(result[3]) if len(result) > 3 else {}
            csp = extra.pop("_csp", None)
            extra.setdefault("Cache-Control", "no-store" if private or status != 200 else "public, max-age=60")
            if private:
                extra.setdefault("CDN-Cache-Control", "no-store")
                extra.setdefault("Cloudflare-CDN-Cache-Control", "no-store")
            self.send(status, ctype, body, head, extra, csp)

        # ------------------------------------------------------------------ GET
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
            if p.path == "/brand.svg":
                return self.send(200, "image/svg+xml", BRAND.read_bytes(), head, {"Cache-Control": "public, max-age=3600"})
            if p.path == "/wilson.jpg" and PHOTO.exists():
                return self.send(200, "image/jpeg", PHOTO.read_bytes(), head, {"Cache-Control": "public, max-age=86400"})
            if not limiter.allow(self.client_ip()):
                return self.send(429, "text/plain; charset=utf-8", "Muitas requisições. Tente novamente em instantes.", head, {"Retry-After": "30"})
            ctx, has_cookie = self.context()
            key = p.path + "?" + p.query
            cacheable = p.path in CACHEABLE or p.path.startswith("/vaga/")
            use_cache = cacheable and not has_cookie
            cached = cache.get(key) if use_cache else None
            if cached is None:
                try:
                    with closing(readonly(db_path)) as db:
                        cached = route_get(db, p.path, parse_qs(p.query, max_num_fields=20), time.time(), ctx)
                except (sqlite3.Error, OSError, ValueError):
                    return self.send(503, "text/plain; charset=utf-8", "Serviço temporariamente indisponível.", head, {"Retry-After": "60"})
                if use_cache and cached[0] == 200 and len(cached) == 3:
                    cache.put(key, cached)
            self.reply(cached, head, private=bool(ctx.user) or has_cookie or not cacheable)

        def do_GET(self):
            self.serve(False)

        def do_HEAD(self):
            self.serve(True)

        # ----------------------------------------------------------------- POST
        def read_form(self):
            try:
                length = min(int(self.headers.get("Content-Length") or 0), 8192)
            except ValueError:
                length = 0
            raw = self.rfile.read(length) if length > 0 else b""
            return {k: v[0] for k, v in parse_qs(raw.decode("utf-8", "replace"), keep_blank_values=True, max_num_fields=20).items()}

        def same_origin(self):
            if self.headers.get("Sec-Fetch-Site") == "cross-site":
                return False
            origin = self.headers.get("Origin")
            if origin is None:
                return True    # clientes antigos podem não enviar Origin; CSRF continua obrigatório
            # Atrás do Caddy/Cloudflare, Host pode ser o serviço interno e o transporte é HTTP.
            # Usar exclusivamente a origem pública configurada evita confiar em cabeçalhos
            # X-Forwarded-Host/Proto arbitrários e não enfraquece a proteção contra outros sites.
            expected = PUBLIC_URL if trust_proxy else "http://" + (self.headers.get("Host") or "")
            try:
                actual, allowed = urlsplit(origin), urlsplit(expected)
                def key(url):
                    return (url.scheme.lower(), (url.hostname or "").lower(),
                            url.port or (443 if url.scheme == "https" else 80))
                return (actual.scheme in ("http", "https") and bool(actual.hostname)
                        and not (actual.username or actual.password or actual.path or actual.query or actual.fragment)
                        and key(actual) == key(allowed))
            except ValueError:
                return False

        def invalid_form(self, path, form, ctx, origin_ok):
            # Não refazer a ação rejeitada nem exibir valores enviados por outra origem.
            text = "Sua sessão ou formulário expirou. Preencha a senha novamente e tente continuar."
            if origin_ok and not ctx.user:
                email = (form.get("email") or "").strip()[:254]
                nxt = safe_next(form.get("next"))
                nick = (form.get("nickname") or "")[:24]
                if path == "/cadastro":
                    return (403, *page_register(ctx, text, email, nxt, nick)[1:])
                if path == "/entrar":
                    return page_login(ctx, text, email, nxt, 403)
                if path == "/recuperar":
                    return (403, *page_recover(ctx, text, email)[1:])
            retry = path if path in ("/cadastro", "/entrar", "/recuperar", "/conta") else "/"
            body = ('<article class="prose narrow"><h1>Requisição inválida ou expirada</h1>'
                    '<p>Nenhuma alteração foi realizada. Abra o formulário novamente e tente de novo.</p>'
                    f'<p><a class="cta" href="{esc(retry)}">Voltar e tentar novamente</a></p></article>')
            return resp(403, "text/html; charset=utf-8", shell("Tente novamente — JobFinder", body, ctx))

        def do_POST(self):
            form = self.read_form()                      # sempre esvazia o corpo (evita reset da conexão)
            p = urlsplit(self.path)
            if accounts is None or p.path not in ("/cadastro", "/entrar", "/recuperar", "/sair", "/conta/excluir", "/conta/apelido", "/contato") and not (
                    p.path.startswith("/vaga/") and p.path.endswith(("/candidatura", "/comentar"))
                    or p.path.startswith("/comentario/") and p.path.endswith(("/excluir", "/denunciar"))):
                return self.send(405, "text/plain; charset=utf-8", "Método não permitido", extra={"Allow": "GET, HEAD"})
            if not limiter.allow(self.client_ip()):
                return self.send(429, "text/plain; charset=utf-8", "Muitas requisições.", extra={"Retry-After": "30"})
            ctx, _ = self.context()
            origin_ok = self.same_origin()
            if not origin_ok or not accounts.csrf_valid(form.get("csrf"), ctx.token or None):
                return self.reply(self.invalid_form(p.path, form, ctx, origin_ok), False, private=True)
            if ctx.user and p.path in ("/cadastro", "/entrar", "/recuperar"):
                return self.reply(redirect("/conta"), False, private=True)
            try:
                result = self.route_post(p.path, form, ctx)
            except sqlite3.Error:
                return self.send(503, "text/plain; charset=utf-8", "Serviço temporariamente indisponível.", extra={"Retry-After": "60"})
            self.reply(result, False, private=True)

        def route_post(self, path, form, ctx):
            ip = self.client_ip()
            email = (form.get("email") or "").strip().lower()[:254]
            nxt = safe_next(form.get("next"))
            nick = " ".join((form.get("nickname") or "").split())[:40]
            if path == "/contato":
                vals = {"name": one_line(form.get("name"), 80), "email": email, "message": (form.get("message") or "").strip()[:2000]}
                def about(error="", ok=False, status=None):
                    st, ct, body, hd = page_about_me(ctx, error, ok, None if ok else vals, True)
                    return resp(status or st, ct, body, hd)
                if form.get("website"):                                   # isca anti-robô (campo oculto)
                    return about(ok=True)
                if not mail:
                    return about("O formulário está indisponível. Escreva para " + OWNER_EMAIL + ".", status=503)
                if not (contact_ip.check(ip) and contact_all.check("all")):
                    return about("Muitas mensagens em pouco tempo. Tente mais tarde ou escreva para " + OWNER_EMAIL + ".", status=429)
                if turnstile and not verify(turnstile["secret"], form.get("cf-turnstile-response", ""), ip):
                    return about("Não conseguimos confirmar que você é uma pessoa. Tente de novo.", status=400)
                try:
                    vals["email"] = acc.normalize_email(email)
                except acc.AccountError:
                    return about("Informe um e-mail válido para eu poder responder.", status=400)
                if len(vals["name"]) < 2 or len(vals["message"]) < 10:
                    return about("Preencha seu nome e uma mensagem com pelo menos 10 caracteres.", status=400)
                contact_ip.hit(ip)
                contact_all.hit("all")
                if not sender(mail, mailer.build(mail, vals["name"], vals["email"], vals["message"], ip)):
                    return about("Não consegui enviar agora. Escreva diretamente para " + OWNER_EMAIL + ".", status=502)
                return about(ok=True)
            if path == "/cadastro":
                if not accounts.register_ip.allow(ip):
                    return (429, *page_register(ctx, "Muitos cadastros deste endereço. Tente mais tarde.", email, nxt, nick)[1:])
                if turnstile and not verify(turnstile["secret"], form.get("cf-turnstile-response", ""), ip):
                    return page_register(ctx, "Não conseguimos confirmar que você é uma pessoa. Tente de novo.", email, nxt, nick)
                if form.get("aceito") != "1":
                    return page_register(ctx, "É preciso aceitar a política de privacidade.", email, nxt, nick)
                if not nick:
                    return page_register(ctx, "Escolha um apelido público.", email, nxt, nick)
                try:
                    user_id, code = accounts.register(email, form.get("password", ""), nick)
                except acc.AccountError as exc:
                    return page_register(ctx, str(exc), email, nxt, nick)
                token = accounts.create_session(user_id)
                status, ctype, body = page_recovery_code(Ctx(accounts, token, {"id": user_id, "email": email, "nickname": nick}), code, "Conta criada!")
                return resp(status, ctype, body, self.cookie(token))
            if path == "/entrar":
                if not (accounts.login_ip.check(ip) and accounts.login_email.check(email)):
                    return page_login(ctx, "Muitas tentativas. Aguarde alguns minutos e tente de novo.", email, nxt, 429)
                user_id = accounts.authenticate(email, form.get("password", ""))
                if user_id is None:
                    accounts.login_ip.hit(ip)
                    accounts.login_email.hit(email)
                    return page_login(ctx, "E-mail ou senha incorretos.", email, nxt, 401)
                return redirect(nxt, 303, self.cookie(accounts.create_session(user_id)))
            if path == "/recuperar":
                if not (accounts.recover_ip.check(ip) and accounts.recover_email.check(email)):
                    return resp(429, "text/html; charset=utf-8", page_recover(ctx, "Muitas tentativas. Tente mais tarde.", email)[2])
                try:
                    result = accounts.recover(email, form.get("code", ""), form.get("password", ""))
                except acc.AccountError as exc:
                    return page_recover(ctx, str(exc), email)
                if result is None:
                    accounts.recover_ip.hit(ip)
                    accounts.recover_email.hit(email)
                    return page_recover(ctx, "E-mail ou código de recuperação incorretos.", email)
                user_id, code = result
                token = accounts.create_session(user_id)
                status, ctype, body = page_recovery_code(Ctx(accounts, token, {"id": user_id, "email": email}), code, "Senha redefinida")
                return resp(status, ctype, body, self.cookie(token))
            if not ctx.user:
                return redirect("/entrar")
            if path == "/sair":
                accounts.end_session(ctx.token)
                return redirect("/", 303, self.cookie("", clear=True))
            if path == "/conta/excluir":
                if not accounts.delete_user(ctx.user["id"], form.get("password", "")):
                    return resp(403, "text/html; charset=utf-8", shell("Senha incorreta", '<article class="prose"><h1>Senha incorreta</h1><p>A conta não foi excluída.</p><p><a href="/conta">Voltar</a></p></article>', ctx))
                gone = shell("Conta excluída", '<article class="prose"><h1>Conta excluída</h1><p>Sua conta e todo o seu histórico foram apagados.</p><p><a href="/">Voltar às vagas</a></p></article>', Ctx(accounts))
                return resp(200, "text/html; charset=utf-8", gone, self.cookie("", clear=True))
            if path == "/conta/apelido":
                try:
                    accounts.set_nickname(ctx.user["id"], nick)
                except acc.AccountError as exc:
                    with closing(readonly(db_path)) as db:
                        return (400, *page_account(db, ctx, {}, time.time(), str(exc))[1:])
                return redirect("/conta")
            if path.startswith("/comentario/"):
                cid = path.split("/")[2]
                if cid.isdigit() and len(cid) < 12:
                    if path.endswith("/excluir"):
                        accounts.delete_comment(ctx.user["id"], int(cid))
                    elif accounts.report_hour.allow(ctx.user["id"]):
                        accounts.report_comment(ctx.user["id"], int(cid), form.get("motivo", ""))
                return redirect(safe_next(form.get("next")) if form.get("next") else "/")
            job_id = path.split("/")[2]
            if path.endswith("/comentar") and job_id.isdigit():
                with closing(readonly(db_path)) as db:
                    row = db.execute("SELECT id,title,company FROM postings WHERE id=?", (int(job_id),)).fetchone()
                    if row is None:
                        return resp(404, "text/plain; charset=utf-8", "Not found")
                    try:
                        accounts.add_comment(ctx.user["id"], dict(row), form.get("body", ""))
                    except acc.AccountError as exc:
                        status, ctype, body = page_job(db, int(job_id), time.time(), ctx, accounts.visit(ctx.user["id"], int(job_id)), str(exc))
                        return resp(400, ctype, body)
                return redirect(f"/vaga/{int(job_id)}#comentarios")
            if job_id.isdigit():
                accounts.set_applied(ctx.user["id"], int(job_id), form.get("marcar") == "1")
                return redirect(f"/vaga/{int(job_id)}")
            return resp(404, "text/plain; charset=utf-8", "Not found")

        def log_message(self, fmt, *args):
            pass

    return Handler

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

def main():
    global PUBLIC_URL
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", default="jobfinder.sqlite3")
    p.add_argument("--users-db", default="", help="banco de contas; vazio desliga cadastro e login")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=18770)
    p.add_argument("--trust-proxy", action="store_true", help="usar CF-Connecting-IP para limites por IP")
    p.add_argument("--insecure-cookies", action="store_true", help="cookie sem Secure (apenas desenvolvimento em http)")
    p.add_argument("--turnstile-file", default="", help="JSON {sitekey, secret} do Cloudflare Turnstile; ausente = desligado")
    p.add_argument("--smtp-file", default="", help="JSON com credenciais SMTP do formulário de contato; ausente = formulário desligado")
    p.add_argument("--public-url", default=PUBLIC_URL)
    p.add_argument("--rate", type=int, default=120, help="requisições por minuto por IP")
    a = p.parse_args()
    PUBLIC_URL = a.public_url.rstrip("/")
    server = BoundedServer((a.host, a.port), handler(a.db, a.trust_proxy, a.rate, a.users_db or None, not a.insecure_cookies,
                                                      turnstile=load_turnstile(a.turnstile_file) if a.turnstile_file else None,
                                                      mail=mailer.load_smtp(a.smtp_file) if a.smtp_file else None))
    print(f"JobFinder site: http://{a.host}:{a.port} (contas {'ligadas' if a.users_db else 'desligadas'})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
