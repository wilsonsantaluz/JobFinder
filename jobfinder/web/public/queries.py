"""Consultas SQL somente leitura para busca e facetas do site público."""
import time

from jobfinder.domain import taxonomy
from jobfinder.ingestion.ats import VISIBLE_WINDOW
from jobfinder.web.server import arg

PAGE_SIZE = 25
SORTS = {"recentes": "ORDER BY recency DESC, p.id DESC", "empresa": "ORDER BY p.company COLLATE NOCASE, recency DESC"}
PERIODS = {"1": 86400, "7": 7 * 86400, "30": 30 * 86400}
RECENCY = "COALESCE(p.posted_at,p.first_seen) AS recency"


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
