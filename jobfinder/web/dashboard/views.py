"""Views HTML server-rendered do painel interno de operação."""
from datetime import datetime, timezone
from urllib.parse import urlencode, urlsplit

from jobfinder import paths
from jobfinder.domain.text import esc
from jobfinder.web.dashboard.queries import PAGE_SIZE, conditions, metrics, paginate, query_value

CSS = paths.DASHBOARD_CSS

LABELS = {
    "pending": "Pendente", "running": "Em execução", "retry": "Reagendado", "disabled": "Desativado",
    "careers_found": "Carreiras encontradas", "no_careers_seen": "Sem carreiras encontradas",
    "unreachable": "Inacessível", "confirmed": "Formulário observado", "uncertain": "Incerta", "closed": "Encerrada",
    "not_listed": "Fora da listagem", "needs_review": "Revisão necessária", "site_found": "Site encontrado",
    "ok": "Sucesso", "error": "Erro", "new": "Novo", "active": "Ativo", "empty": "Vazio", "gone": "Removido",
    "visited": "Visitada", "discovered": "Descoberta",
}

NAV = [("/", "Visão geral"), ("/companies", "Empresas"), ("/careers", "Carreiras"), ("/jobs", "Vagas"), ("/boards", "Boards ATS"), ("/queue", "Fila")]


def link(url, label=None):
    try:
        p = urlsplit(str(url))
        if p.scheme not in ("https", "http") or not p.hostname or p.username or p.password:
            raise ValueError()
        return '<a href="' + esc(url) + '" target="_blank" rel="noopener noreferrer">' + esc(label or url) + ' &#8599;</a>'
    except (ValueError, TypeError):
        return esc(label or url)


def date(value):
    if not value:
        return "—"
    try:
        d = datetime.fromtimestamp(value, timezone.utc) if isinstance(value, (int, float)) else datetime.fromisoformat(str(value))
        return d.strftime("%d/%m/%Y %H:%M UTC")
    except (ValueError, OverflowError, OSError):
        return esc(value)


def badge(value):
    tone = "good" if value in ("confirmed", "careers_found", "site_found", "ok", "active") else "warn" if value in ("retry", "uncertain", "needs_review", "pending") else "bad" if value in ("error", "closed", "unreachable", "not_listed", "gone") else "neutral"
    return '<span class="badge ' + tone + '">' + esc(LABELS.get(value, value)) + '</span>'


def table(headers, rows):
    if not rows:
        return '<div class="empty">Nenhum registro nesta seleção.</div>'
    return '<div class="table-wrap"><table><thead><tr>' + ''.join('<th>' + esc(h) + '</th>' for h in headers) + '</tr></thead><tbody>' + ''.join('<tr>' + ''.join('<td>' + str(cell) + '</td>' for cell in row) + '</tr>' for row in rows) + '</tbody></table></div>'


def title_section(title, body, subtitle=""):
    return '<section class="panel"><div class="section-head"><h2>' + esc(title) + '</h2><p>' + esc(subtitle) + '</p></div>' + body + '</section>'


def overview(db):
    m = metrics(db)
    cards = [("Empresas no catálogo", m["companies"], "Domínios identificados"), ("Empresas visitadas", m["visited"], "Histórico de exploração"),
             ("Fontes de carreira", m["career_sources"], "Links institucionais"), ("Vagas abertas (ATS)", m["postings"].get("open", 0), "Lidas da listagem oficial"),
             ("Boards de ATS", sum(m["ats_boards"].values()), "Fontes de vagas monitoradas")]
    result = '<div class="metrics">' + ''.join('<article class="metric"><span>' + esc(a) + '</span><strong>' + esc(b) + '</strong><small>' + esc(c) + '</small></article>' for a, b, c in cards) + '</div>'
    graph = ""
    for label, data in [("Cobertura de empresas", m["company_states"]), ("Fila de descoberta", m["queue"]), ("Perfis empresariais", m["leads"]), ("Boards de ATS", m["ats_boards"]), ("Vagas (ATS)", m["postings"])]:
        total = sum(data.values())
        graph += '<article class="panel bars"><h2>' + esc(label) + '</h2>'
        if not total:
            graph += '<p class="muted">Sem registros.</p>'
        for state, n in sorted(data.items()):
            graph += '<div class="bar-label">' + badge(state) + '<strong>' + esc(n) + '</strong></div><progress value="' + str(n) + '" max="' + str(total) + '"></progress>'
        graph += '</article>'
    result += '<div class="graphs">' + graph + '</div>'
    rows = db.execute("SELECT * FROM catalog_cycles ORDER BY id DESC LIMIT 12").fetchall()
    result += title_section("Rodadas recentes", table(["Início", "Fim", "Tarefas", "Novas empresas", "Visitadas"], [[date(r["started_at"]), date(r["finished_at"]), esc(r["tasks_processed"]), esc(r["new_companies"]), esc(r["visited"])] for r in rows]), "Execuções registradas pelo serviço contínuo")
    return result


def filters(path, q, states=()):
    search = esc(query_value(q, "q"))
    current = query_value(q, "state")
    options = '<option value="">Todos os estados</option>' + ''.join('<option value="' + esc(x) + '"' + (' selected' if current == x else '') + '>' + esc(LABELS.get(x, x)) + '</option>' for x in states)
    return '<form class="filters" method="get" action="' + path + '"><label>Pesquisar<input name="q" value="' + search + '" placeholder="Nome, domínio, setor..."></label><label>Estado<select name="state">' + options + '</select></label><button>Filtrar</button><a class="reset" href="' + path + '">Limpar</a></form>'


def paging(path, q, page, total):
    args = {k: query_value(q, k) for k in ("q", "state") if query_value(q, k)}
    buttons = []
    if page > 1:
        buttons.append('<a href="' + esc(path + "?" + urlencode({**args, "page": page - 1})) + '">Anterior</a>')
    if page * PAGE_SIZE < total:
        buttons.append('<a href="' + esc(path + "?" + urlencode({**args, "page": page + 1})) + '">Próxima</a>')
    return '<div class="paging"><span>' + esc(total) + ' registros · página ' + esc(page) + '</span>' + ''.join(buttons) + '</div>'


def companies(db, q):
    base = """SELECT c.*, (SELECT count(*) FROM career_sources s WHERE s.domain=c.domain) AS careers
        FROM companies c"""
    where, params = conditions(q, ["c.name", "c.domain", "c.sector"], "c.state")
    rows, page, total = paginate(db, base, where, params, " ORDER BY c.name,c.domain", q)
    body = filters("/companies", q, ("pending", "careers_found", "no_careers_seen", "unreachable"))
    body += table(["Empresa", "Setor", "Estado", "Carreiras", "Última visita"], [[esc(r["name"]) + "<div class='sub'>" + link(r["homepage"], r["domain"]) + "</div>", esc(r["sector"]), badge(r["state"]), esc(r["careers"]), date(r["last_checked"])] for r in rows])
    return title_section("Catálogo empresarial", body + paging("/companies", q, page, total), "Empregadores candidatos; não implica que estejam contratando.")


def careers(db, q):
    base = """SELECT s.*, c.name AS company FROM career_sources s JOIN companies c USING(domain)"""
    where, params = conditions(q, ["c.name", "s.domain", "s.url", "s.adapter"], "s.state")
    rows, page, total = paginate(db, base, where, params, " ORDER BY s.last_seen DESC,s.url", q)
    body = filters("/careers", q, ("discovered", "visited")) + table(["Empresa", "Fonte de carreira", "Adaptador", "Estado", "Evidência"], [[esc(r["company"]), link(r["url"], "Abrir página"), esc(r["adapter"]), badge(r["state"]), link(r["evidence_url"], "Origem")] for r in rows])
    return title_section("Fontes de carreira", body + paging("/careers", q, page, total), "Páginas e links detectados nos próprios sites.")


def jobs(db, q):
    base = """SELECT c.name AS company,n.title,n.location,n.url,n.state,n.evidence,n.last_seen AS checked,'Site próprio' AS origin
              FROM native_jobs n JOIN companies c USING(domain)
            UNION ALL SELECT company,title,location,url,status,evidence,checked_at,'Greenhouse' FROM jobs"""
    base = "SELECT * FROM (" + base + ")"
    where, params = conditions(q, ["company", "title", "location"], "state")
    rows, page, total = paginate(db, base, where, params, " ORDER BY checked DESC,url", q)
    body = filters("/jobs", q, ("confirmed", "uncertain", "closed", "not_listed")) + table(["Empresa / cargo", "Local", "Estado registrado", "Verificação", "Fonte"], [[esc(r["company"]) + "<div class='sub'>" + link(r["url"], r["title"]) + "</div>", esc(r["location"]), badge(r["state"]) + "<div class='sub'>" + esc(r["evidence"]) + "</div>", date(r["checked"]), esc(r["origin"])] for r in rows])
    return title_section("Vagas observadas", body + paging("/jobs", q, page, total), "Histórico: mesmo um formulário observado precisa ser revalidado antes de candidatar.")


def boards(db, q):
    base = "SELECT * FROM ats_boards"
    where, params = conditions(q, ["company", "board", "ats"], "state")
    rows, page, total = paginate(db, base, where, params, " ORDER BY open_count DESC,company", q)
    body = filters("/boards", q, ("new", "active", "empty", "error", "gone")) + table(["Empresa / board", "ATS", "Estado", "Abertas", "Última leitura", "Origem / erro"], [[esc(r["company"]) + "<div class='sub'>" + esc(r["board"]) + "</div>", esc(r["ats"]), badge(r["state"]), esc(r["open_count"]), date(r["last_ok"]), esc(r["source"]) + ("<div class='sub'>" + esc(r["last_error"]) + "</div>" if r["last_error"] else "")] for r in rows])
    return title_section("Boards de ATS", body + paging("/boards", q, page, total), "Fontes públicas de vagas lidas a cada 6 horas.")


def queue(db, q):
    where, params = conditions(q, ["source", "url", "kind"], "state")
    rows, page, total = paginate(db, "SELECT * FROM catalog_tasks", where, params, " ORDER BY next_due,id", q)
    body = filters("/queue", q, ("pending", "running", "retry", "disabled")) + table(["Fonte / tarefa", "Estado", "Tentativas", "Próxima execução", "Último erro"], [[esc(r["source"]) + "<div class='sub'>" + link(r["url"], r["kind"]) + "</div>", badge(r["state"]), esc(r["attempts"]), date(r["next_due"]) if r["next_due"] else "Agora", esc(r["last_error"] or "—")] for r in rows])
    return title_section("Fila de descoberta", body + paging("/queue", q, page, total), "Agendamento persistente e reintentos.")


VIEWS = {"/": overview, "/companies": companies, "/careers": careers, "/jobs": jobs, "/boards": boards, "/queue": queue}


def render(db, path, q):
    if path not in VIEWS:
        raise KeyError(path)
    nav = "".join('<a' + (' class="active" aria-current="page"' if path == route else '') + ' href="' + route + '">' + esc(label) + '</a>' for route, label in NAV)
    content = overview(db) if path == "/" else VIEWS[path](db, q)
    return '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>JobFinder — Catálogo</title><link rel="stylesheet" href="/dashboard.css"></head><body><aside><a class="brand" href="/"><span class="logo">JF</span><div>JobFinder<small>INTELIGÊNCIA DE MERCADO</small></div></a><nav>' + nav + '</nav><div class="side-foot">Monitoramento somente leitura</div></aside><main><header><div><span class="eyebrow">CATÁLOGO NACIONAL</span><h1>' + esc(dict(NAV)[path]) + '</h1></div><a class="refresh" href="' + esc(path + '?' + urlencode({k: v[0] for k, v in q.items() if v})) + '">Atualizar</a></header>' + content + '<footer>JobFinder · Evidências de fontes públicas · Nenhuma candidatura automática neste painel</footer></main></body></html>'
