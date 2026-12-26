"""Company-first discovery and persistent evidence. Standard library only."""
import re
import sqlite3
import time
from argparse import ArgumentTypeError
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit

from jobfinder.domain.evidence import candidate, classify_application
from jobfinder.domain.text import norm
from jobfinder.infra.http_client import canonical, domain_key, safe_url, same_site
from jobfinder.ingestion.ats import totvs
from jobfinder.ingestion.directories import Document, SOCIAL, member_links
from jobfinder.ingestion.legacy_greenhouse import SCHEMA, utcnow

SCHEMA_KB = """
CREATE TABLE IF NOT EXISTS companies (
 domain TEXT PRIMARY KEY, name TEXT NOT NULL, homepage TEXT NOT NULL,
 sector TEXT NOT NULL, discovered_at TEXT NOT NULL, last_checked TEXT,
 state TEXT NOT NULL DEFAULT 'pending'
);
CREATE TABLE IF NOT EXISTS company_evidence (
 domain TEXT NOT NULL REFERENCES companies(domain), source_url TEXT NOT NULL,
 label TEXT NOT NULL, observed_at TEXT NOT NULL,
 PRIMARY KEY(domain, source_url)
);
CREATE TABLE IF NOT EXISTS career_sources (
 domain TEXT NOT NULL REFERENCES companies(domain), url TEXT NOT NULL,
 adapter TEXT NOT NULL, board TEXT, evidence_url TEXT NOT NULL,
 first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, state TEXT NOT NULL,
 PRIMARY KEY(domain,url)
);
CREATE TABLE IF NOT EXISTS company_priority (
 domain TEXT PRIMARY KEY, priority INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS discovery_runs (
 id INTEGER PRIMARY KEY, started_at TEXT NOT NULL, finished_at TEXT,
 discovered INTEGER NOT NULL DEFAULT 0, visited INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS observations (
 id INTEGER PRIMARY KEY, run_id INTEGER REFERENCES discovery_runs(id),
 domain TEXT, url TEXT NOT NULL, kind TEXT NOT NULL, state TEXT NOT NULL,
 reason TEXT NOT NULL, checked_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS native_jobs (
 domain TEXT NOT NULL REFERENCES companies(domain), url TEXT NOT NULL,
 title TEXT NOT NULL, location TEXT NOT NULL, description TEXT NOT NULL,
 published TEXT, expires TEXT, state TEXT NOT NULL, evidence TEXT NOT NULL,
 first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, run_id INTEGER NOT NULL,
 PRIMARY KEY(domain,url)
);
CREATE INDEX IF NOT EXISTS idx_company_rotation ON companies(last_checked);
CREATE INDEX IF NOT EXISTS idx_native_jobs_run ON native_jobs(run_id,state);
"""
WRITE_GAP = 0.2
CAREER = re.compile(r"trabalhe.conosco|venha.fazer.parte|carreiras?|oportunidades|area.do.candidato|"
                    r"talentos|careers?|join.us|jobs|work.with.us|vagas", re.I)
ATS = {"job-boards.greenhouse.io", "boards.greenhouse.io", "jobs.lever.co", "jobs.ashbyhq.com",
       "jobs.quickin.io", "apply.workable.com", "jobs.smartrecruiters.com", "careers.smartrecruiters.com",
       "atracaodetalentos.totvs.app"}
ATS_SUFFIX = (".recruitee.com", ".gupy.io", ".inhire.app", ".vagas.solides.com.br")


def is_ats_host(host):
    return host in ATS or host.endswith(ATS_SUFFIX)


def add_company(db, name, homepage, sector, source, label=""):
    homepage = canonical(homepage)
    host = domain_key(safe_url(homepage))
    if any(same_site(host, x) for x in SOCIAL):
        return False
    now = utcnow()
    cursor = db.execute("INSERT OR IGNORE INTO companies(domain,name,homepage,sector,discovered_at) VALUES(?,?,?,?,?)",
                        (host, name, homepage, sector, now))
    db.execute("""INSERT INTO company_evidence VALUES(?,?,?,?)
                  ON CONFLICT(domain,source_url) DO UPDATE SET observed_at=excluded.observed_at""",
               (host, source, label or name, now))
    return cursor.rowcount == 1


def observe(db, run, domain, url, kind, state, reason):
    db.execute("INSERT INTO observations(run_id,domain,url,kind,state,reason,checked_at) VALUES(?,?,?,?,?,?,?)",
               (run, domain, url, kind, state, str(reason)[:2000], utcnow()))


def discover_directory(db, client, run, source):
    try:
        markup, base = client.page(source["url"])
        if not same_site(safe_url(base), safe_url(source["url"])):
            raise ValueError("Diretório redirecionado para outra origem")
        links = list(member_links(markup, base))
        added = sum(add_company(db, name, url, source["sector"], base, name) for name, url in links)
        observe(db, run, None, base, "directory", "ok" if links else "uncertain", f"{len(links)} links de associados; {added} novos")
        return added
    except (OSError, ValueError, KeyError) as exc:
        observe(db, run, None, source["url"], "directory", "error", exc)
        return 0


def adapter_for(url):
    host = safe_url(url)
    path = urlsplit(url).path.strip("/").split("/")
    if host in ("boards.greenhouse.io", "job-boards.greenhouse.io") and path and re.fullmatch(r"[A-Za-z0-9_-]+", path[0]):
        return "greenhouse", path[0]
    first = path[0] if path and path[0] else None
    slug = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,80}")
    if host == "jobs.lever.co" and first and slug.fullmatch(first):
        return "lever", first
    if host == "jobs.ashbyhq.com" and first and slug.fullmatch(first):
        return "ashby", first
    if host == "apply.workable.com" and first and slug.fullmatch(first):
        return "workable", first
    if host in ("jobs.smartrecruiters.com", "careers.smartrecruiters.com") and first and slug.fullmatch(first):
        return "smartrecruiters", first
    if host == totvs.HOST and first and totvs.SLUG.match(first) and first.lower() not in totvs.RESERVED:
        return "totvs", first
    for suffix, name in ((".recruitee.com", "recruitee"), (".gupy.io", "gupy"), (".inhire.app", "inhire"), (".vagas.solides.com.br", "solides")):
        if host.endswith(suffix):
            label = host[:-len(suffix)]
            if re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}", label) and label not in ("portal", "www", "careers", "jobs", "api", "app", "auth", "cdn", "files", "vagas"):
                return name, label
    if is_ats_host(host):
        return "unsupported_ats", None
    return "native", None


def career_links(markup, base, domain):
    links = {}
    for href, label in Document(markup).links:
        try:
            url = canonical(urljoin(base, href))
            host = safe_url(url)
        except ValueError:
            continue
        if not (same_site(host, domain) or is_ats_host(host)):
            continue
        if CAREER.search(norm(label + " " + urlsplit(url).path + " " + host)) or is_ats_host(host) or candidate(label, ""):
            # Skip obvious content/social links and preserve query for sites using IDs.
            if urlsplit(url).path.lower().endswith((".pdf", ".jpg", ".png", ".zip")):
                continue
            links[url] = label
    return links


def store_career(db, domain, url, origin, state):
    adapter, board = adapter_for(url)
    if adapter == "greenhouse":
        url = "https://job-boards.greenhouse.io/" + board
    elif adapter == "totvs":
        url = totvs.board_url(board)
    now = utcnow()
    db.execute("""INSERT INTO career_sources VALUES(?,?,?,?,?,?,?,?)
        ON CONFLICT(domain,url) DO UPDATE SET last_seen=excluded.last_seen,state=excluded.state,
        evidence_url=excluded.evidence_url""", (domain, url, adapter, board, origin, now, now, state))


def walk_json(value):
    if isinstance(value, list):
        for item in value:
            yield from walk_json(item)
    elif isinstance(value, dict):
        kind = value.get("@type", [])
        if "JobPosting" in ([kind] if isinstance(kind, str) else kind if isinstance(kind, list) else []):
            yield value
        if "@graph" in value:
            yield from walk_json(value["@graph"])


def location_text(j):
    loc = j.get("jobLocation") or []
    loc = loc if isinstance(loc, list) else [loc]
    parts = []
    for item in loc:
        if isinstance(item, dict) and isinstance(item.get("address"), dict):
            a = item["address"]
            parts.extend(str(a[k]) for k in ("addressLocality", "addressRegion", "addressCountry") if a.get(k))
    if j.get("jobLocationType"):
        parts.append(str(j["jobLocationType"]))
    return ", ".join(parts)


def expired(value):
    if not value:
        return False
    try:
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if "T" not in str(value):
            return d.date() < datetime.now(timezone.utc).date()
        if d.tzinfo is None:
            return False
        return d < datetime.now(timezone.utc)
    except ValueError:
        return False


def extract_native(db, run, company, url, markup):
    """JSON-LD is publication evidence; require current application evidence separately."""
    domain = company["domain"]
    found = 0
    for j in (j for doc in Document(markup).ld for j in walk_json(doc)):
        title = j.get("title")
        if not isinstance(title, str) or not candidate(title, location_text(j)):
            continue
        org = j.get("hiringOrganization") or {}
        name = org.get("name", "") if isinstance(org, dict) else ""
        org_url = org.get("sameAs") or org.get("url") if isinstance(org, dict) else None
        matches = bool(name and norm(name) == norm(company["name"]))
        if isinstance(org_url, str):
            try:
                matches = matches or same_site(safe_url(org_url), domain)
            except ValueError:
                pass
        try:
            target = canonical(urljoin(url, j.get("url") or url))
            if not same_site(safe_url(target), domain):
                continue
        except (ValueError, TypeError):
            continue
        # Never certify a job from a list item or another employer's metadata.
        if target != canonical(url) or not matches:
            state, why = "uncertain", "Identidade do empregador ou página de detalhe não confirmada"
        elif expired(j.get("validThrough")):
            state, why = "closed", "validThrough expirado"
        else:
            state, why = classify_application(markup)
        now = utcnow()
        db.execute("""INSERT INTO native_jobs VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
          ON CONFLICT(domain,url) DO UPDATE SET title=excluded.title, location=excluded.location,
          description=excluded.description,published=excluded.published,expires=excluded.expires,
          state=excluded.state,evidence=excluded.evidence,last_seen=excluded.last_seen,run_id=excluded.run_id""",
          (domain, target, title, location_text(j), str(j.get("description") or "")[:100000],
           str(j.get("datePosted") or ""), str(j.get("validThrough") or ""), state, why, now, now, run))
        found += 1
    return found


def visit_company(db, client, run, company, page_budget=6):
    domain = company["domain"]
    queue = [(company["homepage"], None)]
    previous = db.execute("SELECT url,evidence_url FROM career_sources WHERE domain=? AND adapter='native' ORDER BY last_seen DESC", (domain,)).fetchall()
    queue.extend((r[0], r[1]) for r in previous)
    seen = set()
    found = 0
    pages = 0
    while queue and pages < page_budget:
        url, origin = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        pages += 1
        try:
            markup, base = client.page(url)
            if not same_site(safe_url(base), domain):
                raise ValueError("Página fora do domínio institucional")
            observe(db, run, domain, base, "page", "ok", "HTML coletado")
            if origin:
                store_career(db, domain, base, origin, "visited")
            found += extract_native(db, run, company, base, markup)
            for dest in career_links(markup, base, domain):
                if dest == base:
                    continue
                adapter, _ = adapter_for(dest)
                store_career(db, domain, dest, base, "discovered")
                if adapter == "native" and dest not in seen:
                    queue.append((dest, base))
        except (OSError, ValueError, TypeError) as exc:
            observe(db, run, domain, url, "page", "error", exc)
    count = db.execute("SELECT count(*) FROM career_sources WHERE domain=?", (domain,)).fetchone()[0]
    good = db.execute("SELECT count(*) FROM observations WHERE run_id=? AND domain=? AND kind='page' AND state='ok'", (run, domain)).fetchone()[0]
    state = "careers_found" if count and good else "no_careers_seen" if good else "unreachable"
    db.execute("UPDATE companies SET last_checked=?,state=? WHERE domain=?", (utcnow(), state, domain))
    return {"domain": domain, "state": state, "sources": count, "native_jobs": found, "pages": pages}


def pick_visits(db, limit, due_before=None):
    """Metade para empresas nunca visitadas e metade para revisitas, para uma carga grande não parar o resto.

    Só volta a ser visitada a empresa em que se achou página de vagas: a que não respondeu ou não tem fica descartada
    (o cadastro permanece, para a importação seguinte não a trazer de volta como nova).
    Entre as novas: primeiro as cadastradas por sementes e diretórios, depois as do CNPJ por porte.
    Vaga que sobrar de um lado é usada pelo outro.
    """
    new = db.execute("""SELECT c.* FROM companies c LEFT JOIN company_priority p USING(domain)
        WHERE c.last_checked IS NULL ORDER BY COALESCE(p.priority,0),c.domain LIMIT ?""", (limit,)).fetchall()
    old = db.execute("""SELECT * FROM companies WHERE last_checked IS NOT NULL AND state='careers_found' AND (? IS NULL OR last_checked<=?)
        ORDER BY last_checked,domain LIMIT ?""", (due_before, due_before, limit)).fetchall()
    first = new[:max(limit - len(old), limit - limit // 2)]
    return first + old[:limit - len(first)]


def run_discovery(db, client, config, limit, page_budget, due_before=None, visit_many=None):
    """Grava empresa por empresa: a escrita não fica presa durante a rodada toda."""
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA + SCHEMA_KB)
    with db:
        run = db.execute("INSERT INTO discovery_runs(started_at) VALUES(?)", (utcnow(),)).lastrowid
        added = sum(add_company(db, s["name"], s["homepage"], s["sector"], s["evidence_url"]) for s in config.get("seeds", []))
        for source in config.get("directories", []):
            if source.get("adapter") == "member_links":
                added += discover_directory(db, client, run, source)
    rows = pick_visits(db, limit, due_before)
    if visit_many:                                # várias ao mesmo tempo (ver ingestion/parallel.py)
        visits = visit_many(rows, run, page_budget)
    else:
        visits = []
        for row in rows:
            with db:
                visits.append(visit_company(db, client, run, row, page_budget))
            time.sleep(WRITE_GAP)                 # dá a vez a quem também grava (importador, job noturno)
    with db:
        db.execute("UPDATE discovery_runs SET finished_at=?,discovered=?,visited=? WHERE id=?", (utcnow(), added, len(visits), run))
    return {"run_id": run, "new_companies": added, "visited": len(visits), "total_companies": db.execute("SELECT count(*) FROM companies").fetchone()[0],
            "visits": visits,
            "native_jobs": [dict(row) for row in db.execute("SELECT * FROM native_jobs WHERE run_id=?", (run,))],
            "observations": [dict(row) for row in db.execute("SELECT * FROM observations WHERE run_id=?", (run,))]}


def positive(x):
    n = int(x)
    if n < 1:
        raise ArgumentTypeError("deve ser positivo")
    return n
