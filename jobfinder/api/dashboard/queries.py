"""Consultas somente leitura sobre jobfinder.sqlite3 para o painel interno."""
PAGE_SIZE = 35

LABELS = {
    "pending": "Pendente", "running": "Em execução", "retry": "Reagendado", "disabled": "Desativado",
    "careers_found": "Carreiras encontradas", "no_careers_seen": "Sem carreiras encontradas",
    "unreachable": "Inacessível", "confirmed": "Formulário observado", "uncertain": "Incerta", "closed": "Encerrada",
    "not_listed": "Fora da listagem", "needs_review": "Revisão necessária", "site_found": "Site encontrado",
    "ok": "Sucesso", "error": "Erro", "new": "Novo", "active": "Ativo", "empty": "Vazio", "gone": "Removido",
    "visited": "Visitada", "discovered": "Descoberta",
}


def count(db, table: str) -> int:
    # Somente nomes constantes internos.
    return db.execute("SELECT count(*) FROM " + table).fetchone()[0]


def group(db, sql: str) -> dict[str, int]:
    return {row[0]: row[1] for row in db.execute(sql)}


def metrics(db) -> dict:
    return {
        "companies": count(db, "companies"),
        "visited": db.execute("SELECT count(*) FROM companies WHERE last_checked IS NOT NULL").fetchone()[0],
        "career_sources": count(db, "career_sources"),
        "native_jobs": count(db, "native_jobs"),
        "board_jobs": count(db, "jobs"),
        "queue": group(db, "SELECT state,count(*) FROM catalog_tasks GROUP BY state"),
        "leads": group(db, "SELECT state,count(*) FROM company_leads GROUP BY state"),
        "company_states": group(db, "SELECT state,count(*) FROM companies GROUP BY state"),
        "native_states": group(db, "SELECT state,count(*) FROM native_jobs GROUP BY state"),
        "board_states": group(db, "SELECT status,count(*) FROM jobs GROUP BY status"),
        "postings": group(db, "SELECT status,count(*) FROM postings GROUP BY status"),
        "ats_boards": group(db, "SELECT state,count(*) FROM ats_boards GROUP BY state"),
    }


def recent_cycles(db, limit: int = 12) -> list[dict]:
    rows = db.execute("SELECT * FROM catalog_cycles ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def _conditions(q: str, state: str, search_cols: list[str], state_col: str) -> tuple[str, list]:
    clauses: list[str] = []
    params: list = []
    q = (q or "")[:250].strip()
    state = (state or "")[:60].strip()
    if q:
        value = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        clauses.append("(" + " OR ".join(c + " LIKE ? ESCAPE '\\'" for c in search_cols) + ")")
        params.extend([value] * len(search_cols))
    if state:
        clauses.append(state_col + "=?")
        params.append(state)
    return (" WHERE " + " AND ".join(clauses) if clauses else ""), params


def _paginate(db, base: str, where: str, params: list, order: str, page: int, size: int = PAGE_SIZE) -> dict:
    pg = max(1, min(100000, page))
    total = db.execute("SELECT count(*) FROM (" + base + where + ")", params).fetchone()[0]
    rows = db.execute(base + where + order + " LIMIT ? OFFSET ?", [*params, size, (pg - 1) * size]).fetchall()
    return {"total": total, "page": pg, "page_size": size, "items": [dict(r) for r in rows]}


def list_companies(db, q: str, state: str, page: int) -> dict:
    base = "SELECT c.*, (SELECT count(*) FROM career_sources s WHERE s.domain=c.domain) AS careers FROM companies c"
    where, params = _conditions(q, state, ["c.name", "c.domain", "c.sector"], "c.state")
    return _paginate(db, base, where, params, " ORDER BY c.name,c.domain", page)


def list_careers(db, q: str, state: str, page: int) -> dict:
    base = "SELECT s.*, c.name AS company FROM career_sources s JOIN companies c USING(domain)"
    where, params = _conditions(q, state, ["c.name", "s.domain", "s.url", "s.adapter"], "s.state")
    return _paginate(db, base, where, params, " ORDER BY s.last_seen DESC,s.url", page)


def list_jobs(db, q: str, state: str, page: int) -> dict:
    base = """SELECT * FROM (
        SELECT c.name AS company,n.title,n.location,n.url,n.state,n.evidence,n.last_seen AS checked,'Site próprio' AS origin
          FROM native_jobs n JOIN companies c USING(domain)
        UNION ALL SELECT company,title,location,url,status,evidence,checked_at,'Greenhouse' FROM jobs
    )"""
    where, params = _conditions(q, state, ["company", "title", "location"], "state")
    return _paginate(db, base, where, params, " ORDER BY checked DESC,url", page)


def list_boards(db, q: str, state: str, page: int) -> dict:
    where, params = _conditions(q, state, ["company", "board", "ats"], "state")
    return _paginate(db, "SELECT * FROM ats_boards", where, params, " ORDER BY open_count DESC,company", page)


def list_queue(db, q: str, state: str, page: int) -> dict:
    where, params = _conditions(q, state, ["source", "url", "kind"], "state")
    return _paginate(db, "SELECT * FROM catalog_tasks", where, params, " ORDER BY next_due,id", page)
