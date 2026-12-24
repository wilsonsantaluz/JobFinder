"""Consultas SQL somente leitura e paginação do painel interno."""
PAGE_SIZE = 35


def count(db, table):
    # Internal constant table names only.
    return db.execute("SELECT count(*) FROM " + table).fetchone()[0]


def group(db, sql):
    return {row[0]: row[1] for row in db.execute(sql)}


def metrics(db):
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


def query_value(q, key, default=""):
    return q.get(key, [default])[0][:250]


def page_number(q):
    try:
        return max(1, min(100000, int(query_value(q, "page", "1"))))
    except ValueError:
        return 1


def paginate(db, base, where, params, order, q):
    page = page_number(q)
    total = db.execute("SELECT count(*) FROM (" + base + where + ")", params).fetchone()[0]
    rows = db.execute(base + where + order + " LIMIT ? OFFSET ?", [*params, PAGE_SIZE, (page - 1) * PAGE_SIZE]).fetchall()
    return rows, page, total


def conditions(q, search_cols, state_col):
    clauses = []
    params = []
    search = query_value(q, "q").strip()
    state = query_value(q, "state").strip()
    if search:
        # Treat %/_ as literals, never interpolate user input.
        value = "%" + search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        clauses.append("(" + " OR ".join(c + " LIKE ? ESCAPE '\\'" for c in search_cols) + ")")
        params.extend([value] * len(search_cols))
    if state:
        clauses.append(state_col + "=?")
        params.append(state)
    return (" WHERE " + " AND ".join(clauses) if clauses else ""), params
