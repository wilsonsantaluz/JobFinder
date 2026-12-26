"""Serviço contínuo de expansão do catálogo de empregadores e sincronização de vagas."""
import csv
import logging
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError

from jobfinder.infra.db import connect_wal
from jobfinder.infra.http_client import DiscoveryClient, domain_key, safe_url, same_site
from jobfinder.ingestion import ats
from jobfinder.ingestion.directories import (
    acate_links,
    heading_members,
    member_links,
    profile_websites,
    table_members,
)
from jobfinder.ingestion.discovery import SCHEMA_KB, add_company, run_discovery
from jobfinder.ingestion.legacy_greenhouse import SCHEMA
from jobfinder.ingestion.parallel import database_path, visit_parallel
from jobfinder.ingestion.queue import QUEUE_SCHEMA, claim, enqueue, finish, retry_after

LOGGER = logging.getLogger("jobfinder.catalog")


def connect(path):
    db = connect_wal(path, timeout=30)
    db.executescript(SCHEMA + SCHEMA_KB + QUEUE_SCHEMA)
    ats.ensure_schema(db)
    return db


def upsert_lead(db, source, url, name, state, domain, now, reason):
    db.execute("""INSERT INTO company_leads VALUES(?,?,?,?,?,?,?)
      ON CONFLICT(source,profile_url) DO UPDATE SET name=excluded.name,state=excluded.state,
        domain=excluded.domain,observed_at=excluded.observed_at,reason=excluded.reason""",
      (source, url, name, state, domain, now, reason))


def load_sources(config):
    sources = {}
    for item in config.get("directories", []):
        if item.get("adapter") in ("member_links", "member_table", "acate_profiles", "heading_members"):
            sources[item["name"]] = item
    return sources


def initialize(db, config):
    with db:
        new = sum(add_company(db, s["name"], s["homepage"], s["sector"], s["evidence_url"]) for s in config.get("seeds", []))
        for name, source in load_sources(config).items():
            kind = "acate_listing" if source["adapter"] == "acate_profiles" else source["adapter"]
            enqueue(db, name, source["url"], kind)
    return new


def fetch_task(client, task, source):
    # Enforce same institutional source even after redirects.
    if not same_site(safe_url(task["url"]), domain_key(safe_url(source["url"]))):
        raise ValueError("Tarefa fora do domínio da fonte")
    html, base = client.page(task["url"])
    if not same_site(safe_url(base), domain_key(safe_url(source["url"]))):
        raise ValueError("Redirecionamento externo")
    return html, base


def _extract_directory_task(kind, html, base, label=""):
    """Despacha a extração de uma tarefa de diretório conforme seu tipo (SRP/OCP)."""
    if kind == "member_links":
        members = list(member_links(html, base))
        if not members:
            raise ValueError("Nenhum membro rotulado; HTML dinâmico ou layout alterado")
        return members, {}, set()
    if kind == "member_table":
        members = list(table_members(html, base))
        if not members:
            raise ValueError("Tabela de associados não localizada ou vazia")
        return members, {}, set()
    if kind == "heading_members":
        members = heading_members(html, base)
        if not members:
            raise ValueError("Nenhum cartão com site de associado encontrado")
        return members, {}, set()
    if kind == "acate_listing":
        profiles, pages = acate_links(html, base)
        if not profiles:
            raise ValueError("Nenhum perfil na listagem; não concluir catálogo vazio")
        return [], profiles, pages
    if kind == "acate_profile":
        sites = profile_websites(html, base)
        if len(sites) != 1:
            return None, len(sites), set()
        return [(label, next(iter(sites)))], {}, set()
    raise ValueError("Adaptador desconhecido")


def process(db, client, task, source, clock=time.time):
    count = 0
    try:
        html, base = fetch_task(client, task, source)
        now = clock()
        kind = task["kind"]
        members, profiles, pages = _extract_directory_task(kind, html, base, task["label"])
        if members is None:
            with db:
                # Record unresolved candidates instead of inventing a domain.
                upsert_lead(db, task["source"], task["url"], task["label"], "needs_review", None, now,
                            f"{profiles} sites explícitos encontrados; revisar")
                finish(db, task, now, True, 0, "Perfil requer revisão", refresh_seconds=7 * 86400)
            return 0
        with db:
            active = db.execute("SELECT lease_token FROM catalog_tasks WHERE id=?", (task["id"],)).fetchone()
            if active is None or active[0] != task["lease_token"]:
                return 0
            for name, url in members:
                count += add_company(db, name, url, source["sector"], base, name)
            for url, label in profiles.items():
                enqueue(db, task["source"], url, "acate_profile", label, due=now)
                db.execute("INSERT OR IGNORE INTO company_leads VALUES(?,?,?,?,?,?,?)",
                           (task["source"], url, label, "pending", None, now, "Perfil observado na listagem"))
            for url in pages:
                enqueue(db, task["source"], url, "acate_listing", due=now)
            if kind == "acate_profile":
                upsert_lead(db, task["source"], task["url"], task["label"], "site_found",
                            domain_key(safe_url(members[0][1])), now, "Site declarado pelo perfil institucional")
            refresh = 7 * 86400 if kind in ("acate_listing", "acate_profile") else 86400
            finish(db, task, now, True, count, f"{len(members)} membros, {len(profiles)} perfis, {len(pages)} páginas", refresh)
        return count
    except (OSError, ValueError, TypeError, KeyError) as exc:
        now = clock()
        delay = retry_after(exc, now)
        if isinstance(exc, HTTPError) and exc.code in (429, 503):
            delay = max(delay, 1800)
        if isinstance(exc, PermissionError) or (isinstance(exc, HTTPError) and exc.code in (401, 403)):
            delay = max(delay, 86400)
        with db:
            due = finish(db, task, now, False, 0, str(exc), delay=delay)
            if delay:
                # Avoid hammering other queued pages of the rate-limited source.
                db.execute("""UPDATE catalog_tasks SET next_due=max(next_due,?)
                    WHERE source=? AND state IN ('pending','retry')""", (due, task["source"]))
        return 0


def cycle(db, client, config, task_limit, visit_limit, page_budget, revisit_hours, boards=0, probes=0, seeds=None, ats_client=None, workers=1):
    sources = load_sources(config)
    added = initialize(db, config)
    now = time.time()
    with db:
        cycle_id = db.execute("INSERT INTO catalog_cycles(started_at) VALUES(?)", (now,)).lastrowid
        # Disabled or removed sources remain in history but cannot be claimed.
        if sources:
            marks = ",".join("?" for _ in sources)
            db.execute(f"UPDATE catalog_tasks SET state='disabled' WHERE source NOT IN ({marks}) AND state!='running'", tuple(sources))
            db.execute(f"UPDATE catalog_tasks SET state='pending' WHERE source IN ({marks}) AND state='disabled'", tuple(sources))
        else:
            db.execute("UPDATE catalog_tasks SET state='disabled' WHERE state!='running'")
    processed = 0
    for _ in range(task_limit):
        task = claim(db, time.time())
        if not task:
            break
        if task["source"] not in sources:
            with db:
                db.execute("UPDATE catalog_tasks SET state='disabled',lease_token=NULL,lease_until=NULL WHERE id=? AND lease_token=?", (task["id"], task["lease_token"]))
            continue
        added += process(db, client, task, sources[task["source"]])
        processed += 1
    visited = 0
    if visit_limit:
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=revisit_hours)).isoformat()
        path, many = database_path(db), None
        if workers > 1 and path:
            def many(rows, run, budget):
                return visit_parallel(path, rows, run, budget, workers, DiscoveryClient)
        result = run_discovery(db, client, {"seeds": [], "directories": []}, visit_limit, page_budget,
                               due_before=cutoff, visit_many=many)
        visited = result["visited"]
    vagas = None
    if boards or probes:
        try:
            if boards:
                ats.discover_portal(db, ats_client or client)
            vagas = ats.sync(db, ats_client or client, boards, probes, seeds)
        except (sqlite3.Error, OSError, ValueError) as exc:
            LOGGER.error("Sincronização de vagas falhou: %s", exc)
    with db:
        db.execute("UPDATE catalog_cycles SET finished_at=?,tasks_processed=?,new_companies=?,visited=? WHERE id=?",
                   (time.time(), processed, added, visited, cycle_id))
    return {"cycle": cycle_id, "tasks_processed": processed, "new_companies": added, "visited": visited, "vagas": vagas, **status(db)}


def status(db):
    return {"companies": db.execute("SELECT count(*) FROM companies").fetchone()[0],
            "leads": dict(db.execute("SELECT state,count(*) FROM company_leads GROUP BY state").fetchall()),
            "queue": dict(db.execute("SELECT state,count(*) FROM catalog_tasks GROUP BY state").fetchall()),
            "career_sources": db.execute("SELECT count(*) FROM career_sources").fetchone()[0],
            "company_states": dict(db.execute("SELECT state,count(*) FROM companies GROUP BY state").fetchall()),
            "ats_boards": dict(db.execute("SELECT state,count(*) FROM ats_boards GROUP BY state").fetchall()),
            "postings": dict(db.execute("SELECT status,count(*) FROM postings GROUP BY status").fetchall())}


def export_csv(db, path):
    rows = db.execute("""SELECT c.domain,c.name,c.homepage,c.sector,c.state,c.discovered_at,c.last_checked,
      (SELECT group_concat(e.source_url,'; ') FROM company_evidence e WHERE e.domain=c.domain) AS evidence_urls
      FROM companies c ORDER BY c.name""")
    with open(path, "w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow([d[0] for d in rows.description])
        for row in rows:
            # Avoid formula injection when opening untrusted directory data in Excel.
            writer.writerow([("'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@", "\t", "\r")) else v) for v in row])
