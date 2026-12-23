"""Coleta de vagas por APIs/páginas públicas de ATS e controle de frescor.

Regras de integridade:
- Uma vaga só é marcada como encerrada quando a listagem oficial do board foi lida COM SUCESSO e ela não aparece
  mais (listagem vazia exige 3 leituras seguidas). Falha de rede nunca encerra vagas.
- Cada vaga guarda first_seen, last_seen, posted_at (quando a fonte informa) e closed_at.
- Respeita robots.txt nas páginas HTML (Gupy), limite por host e backoff.
"""
import html as htmllib
import json
import logging
import re
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote

import taxonomy

LOGGER = logging.getLogger("jobfinder.ats")
SCAN_INTERVAL = 6 * 3600          # releitura de cada board
EMPTY_INTERVAL = 24 * 3600
EMPTY_STREAK_TO_CLOSE = 3
VISIBLE_WINDOW = 3 * 86400        # vaga só é exibida se vista nos últimos 3 dias
PROBE_INTERVAL = 30 * 86400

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
CREATE TABLE IF NOT EXISTS ats_probes (
 domain TEXT PRIMARY KEY, probed_at REAL NOT NULL, found TEXT NOT NULL DEFAULT ''
);
"""

SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}$")
LABEL = re.compile(r"^[a-z0-9][a-z0-9-]{0,60}$")

def to_epoch(value):
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        v = float(value)
        return v / 1000 if v > 1e11 else v
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None

def plain(markup, limit=3000):
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", str(markup or ""), flags=re.S | re.I)
    text = htmllib.unescape(re.sub(r"<[^>]+>", " ", text))
    return " ".join(text.split())[:limit]

def load_json(client, url):
    raw, _ = client.get(url)
    return json.loads(raw)

def _job(ext_id, title, url, location="", department="", posted=None, description="",
         flag=None, workplace=None, country_hint=""):
    return {"ext_id": str(ext_id), "title": str(title or "").strip(), "url": str(url or ""),
            "location": str(location or "").strip(), "department": str(department or "").strip(),
            "posted": to_epoch(posted), "description": plain(description), "flag": flag,
            "workplace": workplace, "country_hint": country_hint}

# ---------------------------------------------------------------- adaptadores
def fetch_greenhouse(client, board):
    data = load_json(client, f"https://boards-api.greenhouse.io/v1/boards/{quote(board)}/jobs")
    jobs = data["jobs"]
    if not isinstance(jobs, list):
        raise ValueError("Resposta Greenhouse inválida")
    return [_job(j["id"], j.get("title"), j.get("absolute_url"), (j.get("location") or {}).get("name"),
                 posted=j.get("first_published") or j.get("updated_at")) for j in jobs if j.get("id")]

def fetch_lever(client, board):
    data = load_json(client, f"https://api.lever.co/v0/postings/{quote(board)}?mode=json")
    if not isinstance(data, list):
        raise ValueError("Resposta Lever inválida")
    out = []
    for j in data:
        cat = j.get("categories") or {}
        loc = cat.get("location") or ", ".join(cat.get("allLocations") or [])
        out.append(_job(j["id"], j.get("text"), j.get("hostedUrl"), loc, cat.get("department") or cat.get("team"),
                        j.get("createdAt"), j.get("descriptionPlain"), workplace=j.get("workplaceType"),
                        country_hint=j.get("country") or ""))
    return out

def fetch_ashby(client, board):
    data = load_json(client, f"https://api.ashbyhq.com/posting-api/job-board/{quote(board)}")
    jobs = data["jobs"]
    if not isinstance(jobs, list):
        raise ValueError("Resposta Ashby inválida")
    out = []
    for j in jobs:
        if j.get("isListed") is False:
            continue
        addr = ((j.get("address") or {}).get("postalAddress") or {})
        out.append(_job(j["id"], j.get("title"), j.get("jobUrl"), j.get("location"), j.get("department"),
                        j.get("publishedAt"), j.get("descriptionPlain"), flag=True if j.get("isRemote") else None,
                        workplace=j.get("workplaceType"), country_hint=addr.get("addressCountry") or ""))
    return out

def fetch_smartrecruiters(client, board):
    out, offset = [], 0
    for _ in range(30):
        data = load_json(client, f"https://api.smartrecruiters.com/v1/companies/{quote(board)}/postings?limit=100&offset={offset}")
        content = data["content"]
        if not isinstance(content, list):
            raise ValueError("Resposta SmartRecruiters inválida")
        for j in content:
            loc = j.get("location") or {}
            text = loc.get("fullLocation") or ", ".join(x for x in (loc.get("city"), loc.get("region"), loc.get("country")) if x)
            out.append(_job(j["id"], j.get("name"), f"https://jobs.smartrecruiters.com/{quote(board)}/{j['id']}", text,
                            (j.get("department") or {}).get("label"), j.get("releasedDate"),
                            flag=True if loc.get("remote") else None,
                            workplace="hybrid" if loc.get("hybrid") else None, country_hint=loc.get("country") or ""))
        offset += len(content)
        if not content or offset >= int(data.get("totalFound") or 0):
            break
    return out

def fetch_workable(client, board):
    data = load_json(client, f"https://apply.workable.com/api/v1/widget/accounts/{quote(board)}?details=true")
    jobs = data["jobs"]
    if not isinstance(jobs, list):
        raise ValueError("Resposta Workable inválida")
    out = []
    for j in jobs:
        code = j.get("shortcode")
        url = j.get("url") or (f"https://apply.workable.com/{quote(board)}/j/{code}/" if code else "")
        loc = ", ".join(x for x in (j.get("city"), j.get("state"), j.get("country")) if x)
        out.append(_job(code or j.get("id"), j.get("title"), url, loc, j.get("department"), j.get("published_on"),
                        j.get("description"), flag=True if j.get("telecommuting") else None,
                        country_hint=j.get("country") or ""))
    return out

def fetch_recruitee(client, board):
    if not LABEL.match(board):
        raise ValueError("Board Recruitee inválido")
    data = load_json(client, f"https://{board}.recruitee.com/api/offers/")
    offers = data["offers"]
    if not isinstance(offers, list):
        raise ValueError("Resposta Recruitee inválida")
    out = []
    for j in offers:
        if j.get("status") not in (None, "published"):
            continue
        loc = j.get("location") or ", ".join(x for x in (j.get("city"), j.get("country")) if x)
        out.append(_job(j["id"], j.get("title"), j.get("careers_url"), loc, j.get("department"),
                        j.get("published_at"), j.get("description"), flag=True if j.get("remote") else None,
                        country_hint=j.get("country_code") or ""))
    return out

NEXT_DATA = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)

def fetch_gupy(client, board):
    """Página pública da empresa (robots.txt permite a raiz); vagas vêm embutidas em __NEXT_DATA__."""
    if not LABEL.match(board):
        raise ValueError("Board Gupy inválido")
    markup, _ = client.page(f"https://{board}.gupy.io/")
    m = NEXT_DATA.search(markup)
    if not m:
        raise ValueError("Gupy: dados da página não encontrados")
    props = json.loads(m.group(1))["props"]["pageProps"]
    jobs = props["jobs"]
    if not isinstance(jobs, list):
        raise ValueError("Resposta Gupy inválida")
    out = []
    for j in jobs:
        if "talent_pool" in str(j.get("type", "")):
            continue
        wp = j.get("workplace") or {}
        a = wp.get("address") or {}
        loc = ", ".join(x for x in (a.get("city"), a.get("stateShortName") or a.get("state"), a.get("country")) if x)
        out.append(_job(j["id"], j.get("title"), f"https://{board}.gupy.io/jobs/{j['id']}", loc, j.get("department"),
                        workplace=wp.get("workplaceType"), country_hint="BR" if str(a.get("country", "")).lower() in ("brasil", "brazil") else ""))
    return out

ADAPTERS = {"greenhouse": fetch_greenhouse, "lever": fetch_lever, "ashby": fetch_ashby,
            "smartrecruiters": fetch_smartrecruiters, "workable": fetch_workable,
            "recruitee": fetch_recruitee, "gupy": fetch_gupy}
PROBE_ORDER = ("greenhouse", "lever", "ashby", "gupy", "smartrecruiters", "workable", "recruitee")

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
    rows = tech_jobs(raw)
    baseline = board_row["first_ok"] is None
    new = reopened = closed = 0
    with db:
        seen = set()
        for j in rows:
            seen.add(j["ext_id"])
            current = db.execute("SELECT id,status FROM postings WHERE ats=? AND board=? AND ext_id=?", (ats, board, j["ext_id"])).fetchone()
            if current is None:
                db.execute("""INSERT INTO postings(ats,board,ext_id,company,domain,title,location,country,remote,url,department,
                    description,family,seniority,tags,posted_at,first_seen,last_seen,status,baseline,search,city,city_key,uf)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'open',?,?,?,?,?)""",
                    (ats, board, j["ext_id"], board_row["company"], board_row["domain"], j["title"][:300], j["location"][:300],
                     j["country"], j["remote"], j["url"], j["department"][:200], j["description"], j["family"], j["seniority"],
                     j["tags"], j["posted"], now, now, int(baseline), search_text(board_row["company"], j),
                     j["city"], taxonomy.norm(j["city"]), j["uf"]))
                new += 1
            else:
                if current["status"] == "closed":
                    reopened += 1
                db.execute("""UPDATE postings SET title=?,location=?,country=?,remote=?,url=?,department=?,description=?,family=?,
                    seniority=?,tags=?,posted_at=COALESCE(?,posted_at),last_seen=?,status='open',closed_at=NULL,company=?,search=?,city=?,city_key=?,uf=? WHERE id=?""",
                    (j["title"][:300], j["location"][:300], j["country"], j["remote"], j["url"], j["department"][:200],
                     j["description"], j["family"], j["seniority"], j["tags"], j["posted"], now, board_row["company"],
                     search_text(board_row["company"], j), j["city"], taxonomy.norm(j["city"]), j["uf"], current["id"]))
        prev_open = db.execute("SELECT count(*) FROM postings WHERE ats=? AND board=? AND status='open'", (ats, board)).fetchone()[0] - new - reopened
        streak = board_row["empty_streak"]
        if not raw and prev_open > 0:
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

def probe_company(db, client, company, clock=time.time):
    """Tenta cada ATS com os slugs candidatos. Aceita só com evidência de identidade."""
    found = []
    label = (company["domain"] or "").lower().split(".")[0]
    for slug in slug_candidates(company["name"], company["domain"]):
        for ats in PROBE_ORDER:
            if ats in ("recruitee", "gupy") and not LABEL.match(slug):
                continue
            try:
                raw = ADAPTERS[ats](client, slug)
            except HTTPError:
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
        db.execute("INSERT OR REPLACE INTO ats_probes VALUES(?,?,?)", (company["domain"], clock(),
                   ",".join(f"{a}:{s}" for a, s in found)))
    return found

def probe_batch(db, client, limit, clock=time.time):
    if limit <= 0:
        return []
    cutoff = clock() - PROBE_INTERVAL
    rows = db.execute("""SELECT c.domain,c.name FROM companies c LEFT JOIN ats_probes p USING(domain)
        WHERE p.domain IS NULL OR p.probed_at<? ORDER BY p.probed_at IS NOT NULL,p.probed_at,c.domain LIMIT ?""",
        (cutoff, limit)).fetchall()
    return [{"domain": r["domain"], "found": probe_company(db, client, r, clock)} for r in rows]

def sync(db, client, scan_limit=40, probe_limit=25, seeds_path=None, clock=time.time):
    db.row_factory = sqlite3.Row
    ensure_schema(db)
    seeded = load_seeds(db, seeds_path)
    registered = register_from_career_sources(db)
    now = clock()
    due = db.execute("SELECT * FROM ats_boards WHERE state!='disabled' AND next_due<=? ORDER BY next_due LIMIT ?", (now, scan_limit)).fetchall()
    scans = []
    for row in due:
        scans.append(scan_board(db, client, row, clock))
    probes = probe_batch(db, client, probe_limit, clock)
    return {"seeded": seeded, "registered": registered, "scans": len(scans),
            "new": sum(s.get("new", 0) for s in scans), "closed": sum(s.get("closed", 0) for s in scans),
            "errors": [s for s in scans if "error" in s][:10],
            "probed": len(probes), "boards_found": sum(len(p["found"]) for p in probes),
            "open_postings": db.execute("SELECT count(*) FROM postings WHERE status='open'").fetchone()[0]}
