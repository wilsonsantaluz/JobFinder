"""Métricas de IA, do job noturno e de crescimento por origem (somente leitura, para o painel interno)."""
import sqlite3
import time

from jobfinder.infra.llm_ledger import usage_report

DAY = 86400


def _rows(db, sql, params=()):
    try:
        return [dict(r) for r in db.execute(sql, params).fetchall()]
    except sqlite3.OperationalError:               # tabelas do job noturno só existem depois da primeira execução
        return []


def _one(db, sql, params=(), default=0):
    rows = _rows(db, sql, params)
    value = next(iter(rows[0].values()), None) if rows else None
    return default if value is None else value


def render_report(db) -> dict:
    return {
        "rendered": _one(db, "SELECT count(*) FROM render_state"),
        "with_jobs": _one(db, "SELECT count(*) FROM render_state WHERE jobs>0"),
        "with_new_ats": _one(db, "SELECT count(*) FROM render_state WHERE boards>0"),
        "errors": _one(db, "SELECT count(*) FROM render_state WHERE status='error'"),
        "companies": _one(db, "SELECT count(*) FROM companies"),
        "by_via": _rows(db, "SELECT CASE WHEN via='' THEN 'sem vagas' ELSE via END AS via, count(*) AS n FROM render_state GROUP BY via ORDER BY n DESC"),
        "last_rendered_at": _one(db, "SELECT max(last_rendered) FROM render_state", default=None),
        "open_rendered": _one(db, "SELECT count(*) FROM postings WHERE ats='rendered' AND status='open'"),
    }


def growth_report(db, now=None) -> dict:
    """De onde vieram as vagas e os boards das últimas 24h (explica saltos no total).

    `new_postings_24h` ignora a primeira leitura de cada board (baseline), que não é vaga nova e sim carga inicial."""
    since = (time.time() if now is None else now) - DAY
    return {
        "open_by_ats": _rows(db, "SELECT ats, count(*) AS total, sum(country='BR') AS br FROM postings WHERE status='open' GROUP BY ats ORDER BY total DESC"),
        "new_postings_24h": _rows(db, "SELECT ats, count(*) AS total, sum(country='BR') AS br FROM postings "
                                      "WHERE status='open' AND baseline=0 AND first_seen>? GROUP BY ats ORDER BY total DESC", (since,)),
        "new_boards_24h": _rows(db, "SELECT ats, source, count(*) AS n FROM ats_boards WHERE added_at>? GROUP BY ats, source ORDER BY n DESC", (since,)),
        "top_new_boards_24h": _rows(db, """SELECT b.ats, b.board, b.company, b.source, b.open_count AS open_total,
            (SELECT count(*) FROM postings p WHERE p.ats=b.ats AND p.board=b.board AND p.status='open' AND p.country='BR') AS open_br
            FROM ats_boards b WHERE b.added_at>? ORDER BY b.open_count DESC LIMIT 8""", (since,)),
    }


def ai_overview(db) -> dict:
    return {"ai": usage_report(db), "render": render_report(db), "growth": growth_report(db)}
