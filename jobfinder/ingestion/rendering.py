"""Job noturno: relê com navegador (JavaScript executado) as empresas que a coleta estática não conseguiu cobrir.

Para cada empresa sem board de ATS ativo, a página de carreiras é renderizada e processada em camadas, da mais
barata e confiável para a menos:
  1. links para ATS conhecidos (viram boards lidos pela API oficial nos ciclos normais, sem custo de IA);
  2. JSON-LD JobPosting confirmado;
  3. (plano B) extração por LLM, com verificação determinística (ver ai_extract).
Vagas das camadas 2 e 3 entram em `postings` sob o pseudo-ATS 'rendered' e seguem as regras de frescor do projeto.
"""
import logging
import sqlite3
import time

from jobfinder.infra.http_client import safe_url, same_site
from jobfinder.infra.llm import BudgetExceeded, LlmError
from jobfinder.ingestion import ai_extract
from jobfinder.ingestion.ats import RENDERED, VISIBLE_WINDOW, apply_listing, ensure_schema, register_from_career_sources, tech_jobs
from jobfinder.ingestion.ats.adapters import ADAPTERS, _job
from jobfinder.ingestion.discovery import SCHEMA_KB, adapter_for, career_links, extract_native, observe, store_career
from jobfinder.ingestion.legacy_greenhouse import SCHEMA, utcnow

LOGGER = logging.getLogger("jobfinder.render")
SCHEMA_RENDER = """
CREATE TABLE IF NOT EXISTS render_state (
 domain TEXT PRIMARY KEY, last_rendered REAL NOT NULL, status TEXT NOT NULL,
 jobs INTEGER NOT NULL DEFAULT 0, boards INTEGER NOT NULL DEFAULT 0, via TEXT NOT NULL DEFAULT '', error TEXT
);
"""
REVISIT_FOUND = 7 * 86400          # empresa com vagas extraídas: relê semanalmente
REVISIT_EMPTY = 14 * 86400         # nada encontrado: tenta de novo em 2 semanas (o site pode mudar; a IA pode ter errado)
MAX_PAGES_PER_COMPANY = 3
MAX_JOBS_PER_COMPANY = 120


def ensure_schema_render(db):
    db.executescript(SCHEMA + SCHEMA_KB)
    ensure_schema(db)
    db.executescript(SCHEMA_RENDER)


def pick_companies(db, now, limit):
    """Empresas já visitadas, sem board de ATS ativo, nunca renderizadas (ou vencidas), as com página de carreiras primeiro."""
    return db.execute("""
        SELECT c.domain,c.name,c.homepage,
               EXISTS(SELECT 1 FROM career_sources s WHERE s.domain=c.domain AND s.adapter='native') AS has_careers
        FROM companies c LEFT JOIN render_state r ON r.domain=c.domain
        WHERE c.state IN ('careers_found','no_careers_seen')
          AND NOT EXISTS(SELECT 1 FROM ats_boards b WHERE b.domain=c.domain AND b.ats!=? AND b.state IN ('new','active','empty'))
          AND (r.domain IS NULL
               OR (r.jobs>0 OR r.boards>0) AND r.last_rendered<?
               OR r.last_rendered<?)
        ORDER BY r.domain IS NOT NULL, has_careers DESC, r.last_rendered, c.domain LIMIT ?""",
        (RENDERED, now - REVISIT_FOUND, now - REVISIT_EMPTY, limit)).fetchall()


def candidate_urls(db, company):
    rows = db.execute("SELECT url FROM career_sources WHERE domain=? AND adapter='native' ORDER BY last_seen DESC LIMIT ?",
                      (company["domain"], MAX_PAGES_PER_COMPANY - 1)).fetchall()
    urls = [r[0] for r in rows] + [company["homepage"]]
    return list(dict.fromkeys(urls))[:MAX_PAGES_PER_COMPANY]


def ensure_rendered_board(db, company, now):
    db.execute("""INSERT OR IGNORE INTO ats_boards(ats,board,company,domain,source,state,added_at,next_due)
                  VALUES(?,?,?,?,'render','active',?,?)""", (RENDERED, company["domain"], company["name"], company["domain"], now, now + 10 * 365 * 86400))
    return db.execute("SELECT * FROM ats_boards WHERE ats=? AND board=?", (RENDERED, company["domain"])).fetchone()


def supported_sources(db, domain):
    """Quantas fontes de carreira da empresa apontam para um ATS que sabemos ler pela API oficial."""
    marks = ",".join("?" for _ in ADAPTERS)
    return db.execute(f"SELECT count(*) FROM career_sources WHERE domain=? AND board IS NOT NULL AND adapter IN ({marks})", (domain, *ADAPTERS)).fetchone()[0]


def native_confirmed(db, run, domain):
    rows = db.execute("SELECT url,title,location,description,published FROM native_jobs WHERE run_id=? AND domain=? AND state='confirmed'", (run, domain)).fetchall()
    return [_job(r[0], r[1], r[0], r[2], description=r[3]) for r in rows]


def render_company(db, client, renderer, llm, run, company, now, pace=lambda url: None):
    """Processa uma empresa e devolve o resumo; falhas de rede/página viram observações, nunca exceções."""
    domain, raw, via, boards_before = company["domain"], [], "", supported_sources(db, company["domain"])
    pages, errors, ai_error = [], [], ""
    for url in candidate_urls(db, company):
        try:
            safe_url(url)
            if not client.can_fetch(url):
                errors.append("robots.txt")
                continue
            pace(url)
            page = renderer.render(url)
            if not same_site(safe_url(page.url), domain):
                if adapter_for(page.url)[0] == "native":
                    raise ValueError("Página fora do domínio institucional")
                store_career(db, domain, page.url, url, "rendered")      # redirecionou para um ATS: o board é lido pela API oficial
                observe(db, run, domain, page.url, "render", "ok", "Redirecionado para ATS")
                continue
        except (OSError, ValueError, TypeError, TimeoutError) as exc:
            observe(db, run, domain, url, "render", "error", exc)
            errors.append(str(exc)[:120])
            continue
        observe(db, run, domain, page.url, "render", "ok", "Página renderizada com JavaScript")
        pages.append(page)
        for dest in career_links(page.html, page.url, domain):
            if dest != page.url and adapter_for(dest)[0] != "native":
                store_career(db, domain, dest, page.url, "rendered")
        extract_native(db, run, company, page.url, page.html)
    found_boards = supported_sources(db, domain) - boards_before
    if found_boards > 0:
        via = "ats-link"
    raw = native_confirmed(db, run, domain)
    if raw:
        via = "json-ld"
    elif not found_boards and llm and pages:
        try:
            for page in pages:
                raw.extend(ai_extract.extract_jobs(llm, page, domain))
            via = "llm" if raw else via
        except BudgetExceeded as exc:
            ai_error = str(exc)
        except LlmError as exc:
            ai_error = "llm: " + str(exc)[:200]
            LOGGER.warning("LLM falhou em %s: %s", domain, exc)
    raw = list({j["ext_id"]: j for j in raw}.values())[:MAX_JOBS_PER_COMPANY]
    tech = len(tech_jobs(raw))                  # só vagas de tecnologia são gravadas; a contagem reflete isso
    if raw:
        apply_listing(db, ensure_rendered_board(db, company, now), raw, now, close_missing=False)
    status = "ok" if pages else "error"
    db.execute("""INSERT OR REPLACE INTO render_state(domain,last_rendered,status,jobs,boards,via,error) VALUES(?,?,?,?,?,?,?)""",
               (domain, now, status, tech, max(found_boards, 0), via, (ai_error or "; ".join(errors))[:400] or None))
    return {"domain": domain, "status": status, "jobs": tech, "extracted": len(raw), "boards": max(found_boards, 0), "via": via, "error": ai_error or None}


def run_render(db, client, renderer, llm, limit=150, deadline=None, clock=time.time, pace=lambda url: None):
    """Uma noite de trabalho: até `limit` empresas ou até `deadline` (epoch), o que vier primeiro."""
    db.row_factory = sqlite3.Row
    ensure_schema_render(db)
    now = clock()
    with db:
        run = db.execute("INSERT INTO discovery_runs(started_at) VALUES(?)", (utcnow(),)).lastrowid
    results = []
    for company in pick_companies(db, now, limit):
        if deadline and clock() >= deadline:
            break
        with db:
            results.append(render_company(db, client, renderer, llm, run, company, clock(), pace))
    with db:
        registered = register_from_career_sources(db)
        closed = db.execute("UPDATE postings SET status='closed',closed_at=? WHERE ats=? AND status='open' AND last_seen<?",
                            (clock(), RENDERED, clock() - VISIBLE_WINDOW)).rowcount
        db.execute("UPDATE discovery_runs SET finished_at=?,visited=? WHERE id=?", (utcnow(), len(results), run))
    return {"run_id": run, "companies": len(results), "ok": sum(r["status"] == "ok" for r in results),
            "errors": sum(r["status"] == "error" for r in results), "new_boards_registered": registered,
            "jobs_extracted": sum(r["extracted"] for r in results), "tech_jobs": sum(r["jobs"] for r in results), "via": {v: sum(r["via"] == v for r in results) for v in ("ats-link", "json-ld", "llm")},
            "expired_closed": closed, "llm_errors": [r["error"] for r in results if r["error"]][:5]}


def render_status(db):
    db.row_factory = sqlite3.Row
    ensure_schema_render(db)
    one = lambda sql, *a: db.execute(sql, a).fetchone()[0]
    return {"empresas_renderizadas": one("SELECT count(*) FROM render_state"),
            "com_vagas": one("SELECT count(*) FROM render_state WHERE jobs>0"),
            "com_novo_ats": one("SELECT count(*) FROM render_state WHERE boards>0"),
            "vagas_rendered_abertas": one("SELECT count(*) FROM postings WHERE ats=? AND status='open'", RENDERED),
            "pendentes": len(pick_companies(db, time.time(), 100000)),
            "por_via": {r[0] or "-": r[1] for r in db.execute("SELECT via,count(*) FROM render_state GROUP BY via")}}
