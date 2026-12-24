"""Consultas somente leitura sobre jobfinder.sqlite3 para a API pública."""
import time

from jobfinder.domain import taxonomy
from jobfinder.ingestion.ats import VISIBLE_WINDOW

PAGE_SIZE = 25
API_MAX_PAGE_SIZE = 100
SORTS = {
    "recentes": "ORDER BY recency DESC, p.id DESC",
    "empresa": "ORDER BY p.company COLLATE NOCASE, recency DESC",
}
PERIODS = {"1": 86400, "7": 7 * 86400, "30": 30 * 86400}
RECENCY = "COALESCE(p.posted_at,p.first_seen) AS recency"


def clamp_page(page: int) -> int:
    return max(1, min(400, page))


def filters_from(
    *,
    q: str = "",
    familia: str = "",
    nivel: str = "",
    modo: str = "",
    pais: str = "",
    uf: str = "",
    cidade: str = "",
    empresa: str = "",
    periodo: str = "",
    ordem: str = "recentes",
) -> dict[str, str]:
    return {
        "q": (q or "")[:120].strip(),
        "familia": (familia or "")[:60].strip(),
        "nivel": (nivel or "")[:60].strip(),
        "modo": (modo or "")[:60].strip(),
        "pais": (pais or "")[:20].strip(),
        "uf": (uf or "")[:4].strip().upper(),
        "cidade": (cidade or "")[:120].strip(),
        "empresa": (empresa or "")[:120].strip(),
        "periodo": (periodo or "")[:10].strip(),
        "ordem": ordem if ordem in SORTS else "recentes",
    }


# Exterior = tudo que não é Brasil, menos o balde ambíguo "remoto sem país" (que pode ser Brasil ou não).
# A detecção de país só reconhece o Brasil com segurança; vagas de fora costumam ter país vazio (ex.: "Berlin, Germany").
EXTERIOR = "{t}country!='BR' AND NOT ({t}remote='remote' AND {t}country='')"


def where(f: dict[str, str], now: float) -> tuple[str, list]:
    clauses = ["p.status='open'", "p.last_seen>=?"]
    params: list = [now - VISIBLE_WINDOW]
    for term in taxonomy.norm(f["q"]).split()[:6]:
        clauses.append("p.search LIKE ? ESCAPE '\\'")
        escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        params.append(f"%{escaped}%")
    for key, col, allowed in (
        ("familia", "p.family", taxonomy.FAMILY_LABELS),
        ("nivel", "p.seniority", taxonomy.SENIORITY_LABELS),
        ("modo", "p.remote", taxonomy.REMOTE_LABELS),
    ):
        if f[key] in allowed:
            clauses.append(col + "=?")
            params.append(f[key])
    if f["pais"] == "br":
        clauses.append("p.country='BR'")
    elif f["pais"] == "exterior":
        clauses.append(EXTERIOR.replace("{t}", "p."))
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


def search(db, f: dict[str, str], page: int, now: float, size: int = PAGE_SIZE):
    w, params = where(f, now)
    total = db.execute("SELECT count(*) FROM postings p" + w, params).fetchone()[0]
    rows = db.execute(
        f"SELECT p.*, {RECENCY} FROM postings p{w} {SORTS[f['ordem']]} LIMIT ? OFFSET ?",
        [*params, size, (page - 1) * size],
    ).fetchall()
    return rows, total


def facets(db, uf: str, now: float) -> dict:
    uf = (uf or "").strip().upper()
    base = " WHERE status='open' AND last_seen>=?"
    p = [now - VISIBLE_WINDOW]
    out: dict = {}
    for key, col in (("familia", "family"), ("nivel", "seniority"), ("modo", "remote")):
        out[key] = {r[0]: r[1] for r in db.execute(f"SELECT {col},count(*) FROM postings{base} AND {col}!='' GROUP BY {col}", p)}
    out["pais"] = {
        "br": db.execute(f"SELECT count(*) FROM postings{base} AND country='BR'", p).fetchone()[0],
        "global": db.execute(f"SELECT count(*) FROM postings{base} AND remote='remote' AND country=''", p).fetchone()[0],
        "exterior": db.execute(f"SELECT count(*) FROM postings{base} AND " + EXTERIOR.replace("{t}", ""), p).fetchone()[0],
    }
    out["uf"] = {r[0]: r[1] for r in db.execute(f"SELECT uf,count(*) FROM postings{base} AND uf!='' GROUP BY uf", p)}
    out["cidades"] = []
    if uf in taxonomy.BR_STATES:
        rows = db.execute(
            f"SELECT city_key,min(city),count(*) n FROM postings{base} AND uf=? AND city_key!='' GROUP BY city_key ORDER BY n DESC,2 LIMIT 80",
            [*p, uf],
        )
        out["cidades"] = [{"key": r[0], "name": r[1], "count": r[2]} for r in rows]
    out["total"] = db.execute(f"SELECT count(*) FROM postings{base}", p).fetchone()[0]
    out["companies"] = db.execute(f"SELECT count(DISTINCT company) FROM postings{base}", p).fetchone()[0]
    out["last_checked"] = db.execute("SELECT max(last_ok) FROM ats_boards").fetchone()[0]
    out["new_24h"] = db.execute(f"SELECT count(*) FROM postings{base} AND baseline=0 AND first_seen>=?", [*p, time.time() - 86400]).fetchone()[0]
    out["labels"] = {
        "familia": dict(taxonomy.FAMILY_LABELS),
        "nivel": dict(taxonomy.SENIORITY_LABELS),
        "modo": dict(taxonomy.REMOTE_LABELS),
        "uf": dict(taxonomy.BR_STATES),
    }
    return out


def list_companies(db, q: str, now: float) -> list[dict]:
    term = taxonomy.norm((q or "")[:120].strip())
    like = "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    rows = db.execute(
        """SELECT company,count(*) n,max(COALESCE(posted_at,first_seen)) latest FROM postings
           WHERE status='open' AND last_seen>=? AND (?='' OR lower(company) LIKE ? ESCAPE '\\')
           GROUP BY company ORDER BY n DESC,company LIMIT 400""",
        (now - VISIBLE_WINDOW, term, like),
    ).fetchall()
    return [{"company": r["company"], "count": r["n"], "latest": r["latest"]} for r in rows]


def get_job(db, job_id: int):
    return db.execute("SELECT p.* FROM postings p WHERE p.id=?", (job_id,)).fetchone()


def place(row) -> str:
    if row["city"]:
        return f'{row["city"]}{" – " + row["uf"] if row["uf"] else ""}'
    return row["location"] or "Local não informado"


def format_job_item(row, now: float, seen: set[int] | None = None, ncom: dict[int, int] | None = None) -> dict:
    return {
        "id": row["id"],
        "title": row["title"],
        "company": row["company"],
        "location": row["location"],
        "city": row["city"],
        "uf": row["uf"],
        "country": row["country"],
        "remote": row["remote"],
        "family": row["family"],
        "seniority": row["seniority"],
        "tags": [t for t in row["tags"].split(",") if t],
        "url": row["url"],
        "posted_at": row["posted_at"],
        "first_seen": row["first_seen"],
        "last_seen": row["last_seen"],
        "is_new": (not row["baseline"]) and (now - row["first_seen"] < 172800),
        "seen": bool(seen and row["id"] in seen),
        "comments_count": int(ncom.get(row["id"], 0)) if ncom else 0,
    }
