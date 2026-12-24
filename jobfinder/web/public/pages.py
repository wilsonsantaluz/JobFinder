"""Páginas HTML, API JSON, feed Atom, robots.txt e sitemap.xml do site público."""
import json
import time
from datetime import datetime, timezone
from urllib.parse import urlencode

from jobfinder import accounts as acc
from jobfinder.domain import taxonomy
from jobfinder.domain.text import esc
from jobfinder.ingestion.ats import VISIBLE_WINDOW
from jobfinder.web.public.queries import PAGE_SIZE, facets, filters_from, search
from jobfinder.web.public.turnstile import TURNSTILE_CSP
from jobfinder.web.public.ui import (
    PROJECT_URL,
    ago,
    card,
    chips,
    company_mark,
    day,
    field,
    form,
    icon,
    metric,
    msg,
    pager,
    place,
    post_form,
    qs,
    shell,
    turnstile_widget,
)
from jobfinder.web.server import arg, link_ok, page_number

PUBLIC_URL = "https://jobfinder.wrluz.com"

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

PRIVACY = f"""<h1>Privacidade e termos</h1>
<p><strong>Navegar e buscar não exige conta nem cookies.</strong> Criar conta é opcional e serve apenas para guardar seu histórico de vagas.</p>
<h2>Dados que guardamos (somente se você criar conta)</h2>
<ul><li><strong>E-mail</strong>, usado só para identificar a conta (não enviamos e-mails).</li>
<li><strong>Senha</strong>, guardada apenas como hash (scrypt); nunca em texto.</li>
<li><strong>Código de recuperação</strong>, guardado apenas como hash.</li>
<li><strong>Histórico</strong>: vagas que você abriu aqui, se abriu o site da empresa e se marcou "me candidatei" (marcação sua), com datas.</li>
<li><strong>Apelido público e comentários</strong>: o apelido e o texto dos comentários que você publica são públicos. Seu e-mail nunca é exibido. Ao excluir a conta, seus comentários são apagados.</li>
<li><strong>Verificação anti-robô</strong>: no cadastro usamos o Cloudflare Turnstile, que processa dados técnicos do seu navegador para distinguir pessoas de robôs.</li>
<li><strong>Cookie de sessão</strong> estritamente necessário para manter você logado (30 dias). Não usamos cookies de publicidade ou análise.</li></ul>
<h2>Projeto e suporte</h2>
<p>Para sugestões, problemas técnicos ou dúvidas gerais, consulte o <a href="{PROJECT_URL}" rel="noopener noreferrer">repositório do JobFinder no GitHub</a>. Use as opções de denúncia de comentários e de gestão dos dados da conta disponíveis no site. Não publique dados pessoais, senhas ou códigos de recuperação em discussões públicas.</p>
<h2>Seus direitos (LGPD)</h2>
<ul><li><strong>Acesso e portabilidade:</strong> em "Minha conta" você baixa todos os seus dados em JSON.</li>
<li><strong>Exclusão:</strong> em "Minha conta" você apaga a conta e todo o histórico imediatamente e de forma definitiva.</li>
<li>Não vendemos nem compartilhamos seus dados com terceiros.</li></ul>
<h2>Termos</h2>
<ul><li>O serviço é gratuito e fornecido como está, sem garantia de disponibilidade das vagas.</li>
<li>As vagas pertencem às empresas que as publicaram; o JobFinder apenas indica o link oficial.</li>
<li><strong>Comentários:</strong> sem links, e-mails ou telefones, sem ofensas, assédio ou dados de terceiros. Comentários denunciados por várias pessoas são ocultados automaticamente e podem ser removidos, e contas abusivas podem ser bloqueadas.</li>
<li>O e-mail não é verificado. Guarde seu código de recuperação: sem ele, não há como recuperar a senha.</li></ul>"""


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


def page_static(title, content, ctx):
    return 200, "text/html; charset=utf-8", shell(title, '<article class="prose">' + content + "</article>", ctx)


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
    tabs = (f'<nav class="tabs" aria-label="Atividade da conta"><a href="/conta"{" class=active aria-current=page" if not only else ""}>Histórico ({counts["viewed"]})</a>'
            f'<a href="/conta?aba=candidaturas"{" class=active aria-current=page" if only else ""}>Candidaturas marcadas ({counts["applied"]})</a></nav>')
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
        hint = "As vagas que você marcar como candidaturas aparecem aqui." if only else "As vagas que você abrir aparecem neste histórico."
        items = f'<div class="empty account-empty"><strong>Nada por aqui ainda.</strong><p>{hint}</p><a class="ghost" href="/">Buscar vagas</a></div>'
    danger = post_form("/conta/excluir", ctx.csrf, field("password", "Confirme sua senha para excluir a conta", "password", "", 'required autocomplete="current-password"') +
                       '<button class="danger">Excluir minha conta e todo o histórico</button>')
    nick = post_form("/conta/apelido", ctx.csrf, field("nickname", "Apelido público (usado nos comentários)", "text", ctx.user.get("nickname", ""), 'required minlength="3" maxlength="24"') + '<button class="ghost">Salvar apelido</button>')
    pagination = pager({"aba": "candidaturas"} if only else {}, page, total, "/conta") if total > PAGE_SIZE else ""
    body = (f'<div class="account-layout"><section class="page-intro account-intro">'
            f'<div><h1>Minha conta</h1><p class="co">{esc(ctx.user["email"])}</p></div>'
            f'<div class="metrics">{metric("briefcase", counts["viewed"], "vagas vistas")}{metric("check", counts["applied"], "candidaturas marcadas")}</div></section>'
            f'{msg(notice)}<details class="account-profile"{" open" if not ctx.user.get("nickname") else ""}>'
            f'<summary>Apelido: {esc(ctx.user.get("nickname") or "não definido")}</summary>{nick}</details>'
            f'<section class="account-activity" aria-label="Histórico e candidaturas">{tabs}<div class="account-items">{items}</div>{pagination}</section>'
            '<section class="account-data" aria-label="Seus dados"><div class="account-data-header"><h2>Seus dados</h2>'
            '<a class="ghost" href="/conta/exportar">Baixar meus dados (JSON)</a></div>'
            f'<details class="account-delete"><summary>Excluir conta</summary>{danger}</details></section></div>')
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


def robots(public_url=PUBLIC_URL):
    return (200, "text/plain; charset=utf-8", "User-agent: *\nAllow: /\nDisallow: /ir/\nDisallow: /conta\nDisallow: /cadastro\nDisallow: /entrar\nDisallow: /recuperar\n"
            "Disallow: /api/\nDisallow: /comentario/\nSitemap: " + public_url + "/sitemap.xml\n")


def sitemap(db, now, public_url=PUBLIC_URL):
    urls = [(public_url + p, None) for p in ("/", "/empresas", "/sobre", "/privacidade")]
    for r in db.execute("SELECT id,last_seen FROM postings WHERE status='open' AND last_seen>=? ORDER BY last_seen DESC LIMIT 20000", (now - VISIBLE_WINDOW,)):
        urls.append((f"{public_url}/vaga/{r['id']}", r["last_seen"]))
    items = "".join(f"<url><loc>{esc(u)}</loc>" + (f"<lastmod>{datetime.fromtimestamp(m, timezone.utc).strftime('%Y-%m-%d')}</lastmod>" if m else "") + "</url>" for u, m in urls)
    return 200, "application/xml; charset=utf-8", '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + items + "</urlset>"
