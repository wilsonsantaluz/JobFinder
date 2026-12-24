"""Primitivas de apresentação, layout base e componentes HTML do site público."""
import hashlib
import time
from datetime import datetime, timezone
from urllib.parse import urlencode

from jobfinder import paths
from jobfinder.domain import taxonomy
from jobfinder.domain.text import esc
from jobfinder.web.public.queries import PAGE_SIZE

CSS = paths.SITE_CSS
BRAND = paths.BRAND_SVG
PROJECT_URL = "https://github.com/wilsonsantaluz/JobFinder"

# All SVG paths are static, never sourced from job postings.
ICONS = {
    "search": '<circle cx="11" cy="11" r="7"/><path d="m16 16 4 4"/>',
    "arrow": '<path d="M5 12h14m-6-6 6 6-6 6"/>',
    "filter": '<path d="M4 7h16M7 12h10m-7 5h4"/><circle cx="7" cy="7" r="2" fill="currentColor" stroke="none"/>',
    "check": '<path d="m5 12 4 4L19 6"/>',
    "pin": '<path d="M20 10c0 5-8 10-8 10S4 15 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.5"/>',
    "briefcase": '<rect x="3" y="7" width="18" height="14" rx="3"/><path d="M8 7V4h8v3M3 13h18"/>',
    "building": '<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 7h1m4 0h1M9 11h1m4 0h1M9 15h1m4 0h1M10 21v-3h4v3"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "external": '<path d="M13 5h6v6m0-6-9 9m7-1v6H5V7h6"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21v-3a8 8 0 0 1 16 0v3"/>',
}


def css_version():
    try:
        return hashlib.sha1(CSS.read_bytes() + BRAND.read_bytes()).hexdigest()[:10]
    except OSError:
        return "0"


CSS_VERSION = css_version()          # muda a URL do CSS a cada alteração: navegadores e Cloudflare não servem versão velha


def icon(name):
    return ('<svg class="icon" width="20" height="20" viewBox="0 0 24 24" fill="none" '
            'stroke="currentColor" stroke-width="1.7" stroke-linecap="round" '
            'stroke-linejoin="round" aria-hidden="true" focusable="false">' + ICONS[name] + '</svg>')


def company_mark(name):
    words = [w for w in str(name).split() if w and w[0].isalnum()]
    initials = "".join(w[0] for w in words[:2]).upper() or "J"
    hue = sum(ord(c) for c in str(name)) % 5
    return f'<span class="company-mark mark-{hue}" aria-hidden="true">{escape(initials)}</span>'


def metric(symbol, value, label):
    return (f'<div class="metric">{icon(symbol)}<div><strong>{escape(str(value))}</strong>'
            f'<span>{escape(label)}</span></div></div>')


escape = esc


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


class Ctx:
    """Contexto de uma requisição: quem está logado e tokens CSRF."""

    def __init__(self, accounts=None, token="", user=None, sitekey=""):
        self.accounts, self.token, self.user, self.sitekey = accounts, token, user, sitekey

    @property
    def on(self):
        return self.accounts is not None

    @property
    def csrf(self):
        if not self.on:
            return ""
        return self.accounts.csrf_for_session(self.token) if self.user else self.accounts.csrf_anonymous()


def shell(title, body, ctx=None, desc="Vagas de tecnologia verificadas direto nas fontes oficiais das empresas."):
    ctx = ctx or Ctx()
    if ctx.on and ctx.user:
        auth = ('<a href="/conta">Minha conta</a><form method="post" action="/sair" class="inline">'
                f'<input type="hidden" name="csrf" value="{esc(ctx.csrf)}"><button class="linklike">Sair</button></form>')
    elif ctx.on:
        auth = '<a href="/entrar">Entrar</a><a class="btn-small" href="/cadastro">Criar conta</a>'
    else:
        auth = ""
    project = f'<a href="{PROJECT_URL}" rel="noopener noreferrer">GitHub</a>'
    brand = '<img class="logo" src="/brand.svg?v=' + CSS_VERSION + '" width="38" height="38" alt="">'
    return ('<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{esc(title)}</title><meta name="description" content="{esc(desc)}"><meta name="robots" content="index,follow">'
            '<link rel="stylesheet" href="/site.css?v=' + CSS_VERSION + '"><link rel="icon" type="image/svg+xml" href="/brand.svg?v=' + CSS_VERSION + '">'
            '<link rel="alternate" type="application/atom+xml" href="/feed.xml" title="Novas vagas"></head><body>'
            '<a class="skip" href="#conteudo">Pular para o conteúdo</a><header class="top"><div class="top-inner">'
            f'<a class="brand" href="/">{brand}<span>JobFinder<span class="brand-dot">.</span></span></a>'
            '<nav class="primary-nav" aria-label="Navegação principal"><a href="/">Vagas</a><a href="/empresas">Empresas</a><a href="/sobre">Como funciona</a>' + project + '</nav>'
            f'<div class="auth">{auth}</div></div></header>'
            f'<main id="conteudo">{body}</main>'
            '<footer><div class="foot-brand"><a class="brand" href="/">' + brand + '<span>JobFinder<span class="brand-dot">.</span></span></a>'
            '<p>Vagas de tecnologia, direto da fonte. Confirme sempre a oportunidade no canal oficial.</p></div>'
            '<nav aria-label="Rodapé"><a href="/privacidade">Privacidade e termos</a>' + project + '</nav></footer></body></html>')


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


def post_form(action, csrf, inner, cls="form"):
    return f'<form method="post" action="{esc(action)}" class="{cls}"><input type="hidden" name="csrf" value="{esc(csrf)}">{inner}</form>'


def msg(text, kind="error"):
    return f'<!--email_off--><p class="msg {kind}" role="{"alert" if kind == "error" else "status"}">{esc(text)}</p><!--/email_off-->' if text else ""


def field(name, label, kind="text", value="", extra=""):
    return f'<label>{esc(label)}<input type="{kind}" name="{name}" value="{esc(value)}" {extra}></label>'


def turnstile_widget(ctx):
    return ('<div class="cf-turnstile" data-sitekey="' + esc(ctx.sitekey) + '"></div><script src="https://challenges.cloudflare.com/turnstile/v0/api.js" async defer></script>') if ctx.sitekey else ""
