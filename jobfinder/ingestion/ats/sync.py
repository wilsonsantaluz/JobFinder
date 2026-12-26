"""Normalização, persistência, frescor/encerramento e sondagem de boards de ATS.

Regras de integridade:
- Uma vaga só é marcada como encerrada quando a listagem oficial do board foi lida COM SUCESSO e ela não aparece
  mais (listagem vazia exige 3 leituras seguidas). Falha de rede nunca encerra vagas.
- Cada vaga guarda first_seen, last_seen, posted_at (quando a fonte informa) e closed_at.
- Respeita robots.txt nas páginas HTML (Gupy), limite por host e backoff.
"""
import json
import logging
import re
import sqlite3
import time
from pathlib import Path
from urllib.error import HTTPError

from jobfinder.domain import taxonomy
from jobfinder.ingestion.ats import totvs
from jobfinder.ingestion.ats.adapters import ADAPTERS, LABEL, PROBE_ORDER, SLUG

LOGGER = logging.getLogger("jobfinder.ats")
SCAN_INTERVAL = 6 * 3600          # releitura de cada board
EMPTY_INTERVAL = 24 * 3600
EMPTY_STREAK_TO_CLOSE = 3
VISIBLE_WINDOW = 3 * 86400        # vaga só é exibida se vista nos últimos 3 dias
PROBE_INTERVAL = 30 * 86400
PORTAL_INTERVAL = 6 * 3600
RENDERED = "rendered"             # pseudo-ATS: vagas extraídas de páginas de carreiras renderizadas (job noturno)

SCHEMA_ATS = """
CREATE TABLE IF NOT EXISTS ats_boards (
 ats TEXT NOT NULL, board TEXT NOT NULL, company TEXT NOT NULL, domain TEXT,
 source TEXT NOT NULL DEFAULT 'seed', state TEXT NOT NULL DEFAULT 'new',
 added_at REAL NOT NULL, first_ok REAL, last_scan REAL, last_ok REAL,
 fail_count INTEGER NOT NULL DEFAULT 0, empty_streak INTEGER NOT NULL DEFAULT 0,
 next_due REAL NOT NULL DEFAULT 0, listed_count INTEGER NOT NULL DEFAULT 0,
 open_count INTEGER NOT NULL DEFAULT 0, last_error TEXT,
 PRIMARY KEY(ats,board)
);
CREATE INDEX IF NOT EXISTS idx_ats_boards_due ON ats_boards(state,next_due);
CREATE TABLE IF NOT EXISTS postings (
 id INTEGER PRIMARY KEY, ats TEXT NOT NULL, board TEXT NOT NULL, ext_id TEXT NOT NULL,
 company TEXT NOT NULL, domain TEXT, title TEXT NOT NULL, location TEXT NOT NULL DEFAULT '',
 country TEXT NOT NULL DEFAULT '', remote TEXT NOT NULL DEFAULT '', url TEXT NOT NULL,
 department TEXT NOT NULL DEFAULT '', description TEXT NOT NULL DEFAULT '',
 family TEXT NOT NULL DEFAULT '', seniority TEXT NOT NULL DEFAULT '', tags TEXT NOT NULL DEFAULT '',
 posted_at REAL, first_seen REAL NOT NULL, last_seen REAL NOT NULL, closed_at REAL,
 status TEXT NOT NULL DEFAULT 'open', baseline INTEGER NOT NULL DEFAULT 0,
 search TEXT NOT NULL DEFAULT '',
 city TEXT NOT NULL DEFAULT '', city_key TEXT NOT NULL DEFAULT '', uf TEXT NOT NULL DEFAULT '',
 UNIQUE(ats,board,ext_id)
);
CREATE INDEX IF NOT EXISTS idx_postings_open ON postings(status,last_seen);
CREATE INDEX IF NOT EXISTS idx_postings_first ON postings(first_seen);
CREATE INDEX IF NOT EXISTS idx_postings_board ON postings(ats,board,status);
CREATE TABLE IF NOT EXISTS company_priority (
 domain TEXT PRIMARY KEY, priority INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS ats_probes (
 domain TEXT PRIMARY KEY, probed_at REAL NOT NULL, found TEXT NOT NULL DEFAULT ''
);
"""


# ------------------------------------------------------------ normalização
def classify(job):
    title, dept = job["title"], job["department"]
    remote = taxonomy.remote_kind(job["location"], title, flag=job["flag"], workplace=job["workplace"])
    country = taxonomy.country_of(job["location"], job["country_hint"])
    city, uf = taxonomy.parse_place(job["location"], country)
    return {**job, "country": country, "city": city, "uf": uf, "remote": remote,
            "family": taxonomy.family(title, dept), "seniority": taxonomy.seniority(title),
            "tags": taxonomy.tags(title, job["description"])}


def search_text(company, j):
    uf_name = taxonomy.BR_STATES.get(j.get("uf", ""), "")
    return taxonomy.norm(" ".join((j["title"], company, j["location"], j.get("uf", ""), uf_name, j["department"], j["tags"], j["description"][:600])))


def tech_jobs(raw):
    result = []
    for job in raw:
        if not job["title"] or not job["url"].startswith("https://"):
            continue
        if taxonomy.is_tech(job["title"], job["department"]):
            result.append(classify(job))
    return result


# ----------------------------------------------------------------- persistência
def ensure_schema(db):
    """Cria tabelas e migra bancos antigos (colunas de local) sem perder dados."""
    db.executescript(SCHEMA_ATS)
    cols = {r[1] for r in db.execute("PRAGMA table_info(postings)")}
    migrated = False
    for col in ("city", "city_key", "uf"):
        if col not in cols:
            db.execute(f"ALTER TABLE postings ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")
            migrated = True
    if migrated:
        with db:
            for row in db.execute("SELECT id,location FROM postings WHERE country='BR'").fetchall():
                city, uf = taxonomy.parse_place(row[1], "BR")
                db.execute("UPDATE postings SET city=?,city_key=?,uf=? WHERE id=?", (city, taxonomy.norm(city), uf, row[0]))
    db.executescript("CREATE INDEX IF NOT EXISTS idx_postings_uf ON postings(uf,city_key,status);")


def add_board(db, ats, board, company, domain=None, source="seed", now=None):
    if ats not in ADAPTERS or not SLUG.match(board or ""):
        return False
    return db.execute("""INSERT OR IGNORE INTO ats_boards(ats,board,company,domain,source,added_at)
                         VALUES(?,?,?,?,?,?)""", (ats, board, company, domain, source, now or time.time())).rowcount == 1


def load_seeds(db, path):
    if not path or not Path(path).exists():
        return 0
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    with db:
        return sum(add_board(db, b["ats"], b["board"], b["company"], b.get("domain"), "seed") for b in data.get("boards", []))


def register_from_career_sources(db):
    rows = db.execute("""SELECT s.adapter,s.board,c.name,c.domain FROM career_sources s JOIN companies c USING(domain)
                         WHERE s.board IS NOT NULL AND s.adapter IN (%s)""" % ",".join("?" for _ in ADAPTERS), tuple(ADAPTERS)).fetchall()
    with db:
        return sum(add_board(db, r[0], r[1], r[2], r[3], "career_page") for r in rows)


def discover_portal(db, client, clock=time.time):
    """Cadastra as empresas com vagas em destaque no portal Novo Trampo (plataforma TOTVS)."""
    now, key = clock(), "portal:novotrampo"
    last = db.execute("SELECT probed_at FROM ats_probes WHERE domain=?", (key,)).fetchone()
    if last and now - last[0] < PORTAL_INTERVAL:
        return 0
    try:
        markup, _ = client.page(totvs.PORTAL_URL)
    except (OSError, ValueError) as exc:
        LOGGER.warning("Portal Novo Trampo indisponível: %s", exc)
        return 0
    companies = totvs.portal_companies(markup)
    with db:
        added = sum(add_board(db, "totvs", slug, name, None, "portal", now) for slug, name in companies)
        db.execute("INSERT OR REPLACE INTO ats_probes VALUES(?,?,?)", (key, now, str(len(companies))))
    return added


def _close_missing(db, ats, board, seen, now, reason_ok=True):
    marks = db.execute("SELECT ext_id FROM postings WHERE ats=? AND board=? AND status='open'", (ats, board)).fetchall()
    closed = 0
    for (ext,) in marks:
        if ext not in seen:
            db.execute("UPDATE postings SET status='closed',closed_at=? WHERE ats=? AND board=? AND ext_id=?", (now, ats, board, ext))
            closed += 1
    return closed


def scan_board(db, client, board_row, clock=time.time):
    ats, board = board_row["ats"], board_row["board"]
    now = clock()
    try:
        raw = ADAPTERS[ats](client, board)
    except HTTPError as exc:
        return _failure(db, board_row, now, f"HTTP {exc.code}", gone=exc.code in (404, 410), exc=exc)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return _failure(db, board_row, now, str(exc))
    return apply_listing(db, board_row, raw, now)


def apply_listing(db, board_row, raw, now, close_missing=True):
    """Persiste uma listagem lida da fonte, com as regras de frescor.

    close_missing=False (boards 'rendered', extraídos por navegador/IA): vagas ausentes não são encerradas na hora;
    deixam de ser exibidas sozinhas ao passar da janela de visibilidade, evitando oscilação por omissão do extrator.
    """
    ats, board = board_row["ats"], board_row["board"]
    rows = tech_jobs(raw)
    baseline = board_row["first_ok"] is None
    new = reopened = closed = 0
    with db:
        seen = set()
        for j in rows:
            seen.add(j["ext_id"])
            company = j.get("company") or board_row["company"]       # boards de grupos trazem o nome de cada empresa
            current = db.execute("SELECT id,status FROM postings WHERE ats=? AND board=? AND ext_id=?", (ats, board, j["ext_id"])).fetchone()
            if current is None:
                db.execute("""INSERT INTO postings(ats,board,ext_id,company,domain,title,location,country,remote,url,department,
                    description,family,seniority,tags,posted_at,first_seen,last_seen,status,baseline,search,city,city_key,uf)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'open',?,?,?,?,?)""",
                    (ats, board, j["ext_id"], company, board_row["domain"], j["title"][:300], j["location"][:300],
                     j["country"], j["remote"], j["url"], j["department"][:200], j["description"], j["family"], j["seniority"],
                     j["tags"], j["posted"], now, now, int(baseline), search_text(company, j),
                     j["city"], taxonomy.norm(j["city"]), j["uf"]))
                new += 1
            else:
                if current["status"] == "closed":
                    reopened += 1
                db.execute("""UPDATE postings SET title=?,location=?,country=?,remote=?,url=?,department=?,description=?,family=?,
                    seniority=?,tags=?,posted_at=COALESCE(?,posted_at),last_seen=?,status='open',closed_at=NULL,company=?,search=?,city=?,city_key=?,uf=? WHERE id=?""",
                    (j["title"][:300], j["location"][:300], j["country"], j["remote"], j["url"], j["department"][:200],
                     j["description"], j["family"], j["seniority"], j["tags"], j["posted"], now, company,
                     search_text(company, j), j["city"], taxonomy.norm(j["city"]), j["uf"], current["id"]))
        prev_open = db.execute("SELECT count(*) FROM postings WHERE ats=? AND board=? AND status='open'", (ats, board)).fetchone()[0] - new - reopened
        streak = board_row["empty_streak"]
        if not close_missing:
            streak = 0
        elif not raw and prev_open > 0:
            streak += 1                       # listagem vazia é suspeita: só encerra após várias leituras
            if streak >= EMPTY_STREAK_TO_CLOSE:
                closed = _close_missing(db, ats, board, seen, now)
        else:
            streak = 0
            closed = _close_missing(db, ats, board, seen, now)
        open_now = db.execute("SELECT count(*) FROM postings WHERE ats=? AND board=? AND status='open'", (ats, board)).fetchone()[0]
        interval = EMPTY_INTERVAL if not raw else SCAN_INTERVAL
        db.execute("""UPDATE ats_boards SET state=?,first_ok=COALESCE(first_ok,?),last_scan=?,last_ok=?,fail_count=0,
            empty_streak=?,next_due=?,listed_count=?,open_count=?,last_error=NULL WHERE ats=? AND board=?""",
            ("active" if raw else "empty", now, now, now, streak, now + interval, len(raw), open_now, ats, board))
    return {"ats": ats, "board": board, "listed": len(raw), "tech": len(rows), "new": new, "reopened": reopened, "closed": closed}


def _failure(db, board_row, now, reason, gone=False, exc=None):
    fails = board_row["fail_count"] + 1
    delay = min(86400, 900 * 2 ** min(fails - 1, 8))
    state = "error"
    if gone:
        state = "gone" if fails >= 2 else "error"
        delay = 7 * 86400 if state == "gone" else 3600
    if isinstance(exc, HTTPError) and exc.code in (429, 503):
        delay = max(delay, 1800)
    with db:
        if state == "gone":
            _close_missing(db, board_row["ats"], board_row["board"], set(), now)
        db.execute("UPDATE ats_boards SET state=?,last_scan=?,fail_count=?,next_due=?,last_error=? WHERE ats=? AND board=?",
                   (state, now, fails, now + delay, reason[:500], board_row["ats"], board_row["board"]))
    return {"ats": board_row["ats"], "board": board_row["board"], "error": reason}


# --------------------------------------------------------- descoberta de boards
def slug_candidates(name, domain):
    """Slugs plausíveis a partir do domínio e do nome. Conservador: poucos candidatos."""
    out = []
    label = (domain or "").lower().split(".")[0] if domain else ""
    compact = re.sub(r"[^a-z0-9]", "", taxonomy.norm(name))
    hyphen = re.sub(r"[^a-z0-9]+", "-", taxonomy.norm(name)).strip("-")
    for s in (label, compact, hyphen):
        if s and 3 <= len(s) <= 40 and SLUG.match(s) and s not in out:
            out.append(s)
    return out[:3]


def probe_company(db, client, company, clock=time.time, throttled=None):
    """Tenta cada ATS com os slugs candidatos. Aceita só com evidência de identidade.

    `throttled` junta os ATS que responderam 429 na rodada: ficam de fora até a próxima.
    """
    throttled = set() if throttled is None else throttled
    found, skipped = [], False
    label = (company["domain"] or "").lower().split(".")[0]
    for slug in slug_candidates(company["name"], company["domain"]):
        for ats in PROBE_ORDER:
            if ats in ("recruitee", "gupy", "inhire", "solides") and not LABEL.match(slug):
                continue
            if ats in throttled:
                skipped = True
                continue
            try:
                raw = ADAPTERS[ats](client, slug)
            except HTTPError as exc:
                if exc.code == 429:
                    throttled.add(ats)
                    skipped = True
                continue
            except (OSError, ValueError, KeyError, TypeError):
                continue
            if not raw:
                continue
            # Identidade: slug igual ao rótulo do domínio, ou URLs das vagas apontando para o domínio da empresa.
            if slug == label or any(company["domain"] in j["url"] for j in raw[:5]):
                found.append((ats, slug))
    with db:
        for ats, slug in found:
            add_board(db, ats, slug, company["name"], company["domain"], "probe", clock())
        # Sondagem incompleta por limite do ATS volta em um dia, não em um mês.
        probed_at = clock() - (PROBE_INTERVAL - 86400 if skipped else 0)
        db.execute("INSERT OR REPLACE INTO ats_probes VALUES(?,?,?)", (company["domain"], probed_at,
                   ",".join(f"{a}:{s}" for a, s in found)))
    return found


def probe_batch(db, client, limit, clock=time.time):
    if limit <= 0:
        return []
    cutoff = clock() - PROBE_INTERVAL
    rows = db.execute("""SELECT c.domain,c.name FROM companies c LEFT JOIN ats_probes p USING(domain)
        LEFT JOIN company_priority y USING(domain)
        WHERE p.domain IS NULL OR p.probed_at<?
        ORDER BY p.probed_at IS NOT NULL,p.probed_at,COALESCE(y.priority,0),c.domain LIMIT ?""",
        (cutoff, limit)).fetchall()
    throttled = set()
    return [{"domain": r["domain"], "found": probe_company(db, client, r, clock, throttled)} for r in rows]


def sync(db, client, scan_limit=40, probe_limit=25, seeds_path=None, clock=time.time):
    db.row_factory = sqlite3.Row
    ensure_schema(db)
    seeded = load_seeds(db, seeds_path)
    registered = register_from_career_sources(db)
    now = clock()
    due = db.execute("SELECT * FROM ats_boards WHERE state!='disabled' AND ats!=? AND next_due<=? ORDER BY next_due LIMIT ?", (RENDERED, now, scan_limit)).fetchall()
    scans = []
    for row in due:
        scans.append(scan_board(db, client, row, clock))
    probes = probe_batch(db, client, probe_limit, clock)
    return {"seeded": seeded, "registered": registered, "scans": len(scans),
            "new": sum(s.get("new", 0) for s in scans), "closed": sum(s.get("closed", 0) for s in scans),
            "errors": [s for s in scans if "error" in s][:10],
            "probed": len(probes), "boards_found": sum(len(p["found"]) for p in probes),
            "open_postings": db.execute("SELECT count(*) FROM postings WHERE status='open'").fetchone()[0]}
