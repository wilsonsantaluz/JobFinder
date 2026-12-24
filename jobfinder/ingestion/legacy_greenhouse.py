"""Coletor Greenhouse legado (v0.1), mantido por compatibilidade com tabelas jobs/scans."""
import re
from datetime import datetime, timezone
from urllib.error import HTTPError

from jobfinder.domain.evidence import candidate, classify_application
from jobfinder.domain.text import norm
from jobfinder.infra.http_client import BLOCKED, check_url

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
 company TEXT NOT NULL, external_id TEXT NOT NULL, title TEXT NOT NULL,
 location TEXT NOT NULL, url TEXT NOT NULL, status TEXT NOT NULL,
 evidence TEXT NOT NULL, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
 checked_at TEXT NOT NULL,
 PRIMARY KEY(company, external_id)
);
CREATE TABLE IF NOT EXISTS scans (
 company TEXT, checked_at TEXT, result TEXT, count INTEGER, error TEXT
);
"""


def utcnow():
    return datetime.now(timezone.utc).isoformat()


def assess(client, detail_url, job_url):
    """Exige detalhe atual da API e evidência da página; nunca envia formulário."""
    try:
        detail = client.json(detail_url)
        if not isinstance(detail, dict) or not detail.get("id"):
            return "uncertain", "Detalhe da API sem identificador"
        actual_url = detail.get("absolute_url") or job_url
        check_url(actual_url)
        markup, _ = client.page(actual_url)
        return classify_application(markup)
    except HTTPError as exc:
        if exc.code in (404, 410):
            return "closed", f"HTTP {exc.code} no detalhe/página"
        return "uncertain", f"HTTP {exc.code}; revalidar"
    except (OSError, ValueError, PermissionError) as exc:
        return "uncertain", str(exc)


def scan_board(db, client, source, max_checks=0):
    company = source["company"]
    if any(word in norm(company) for word in BLOCKED):
        raise ValueError("Empresa excluída")
    token = source["board"]
    if not re.fullmatch(r"[A-Za-z0-9_-]+", token):
        raise ValueError("Board inválido")
    if source["adapter"] != "greenhouse":
        raise ValueError("Adaptador ainda não implementado")
    check_url(source["careers_url"])
    api = f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs"
    now = utcnow()
    try:
        payload = client.json(api)
        jobs = payload["jobs"]
        if not isinstance(jobs, list) or any(not isinstance(j, dict) or not j.get("id") for j in jobs):
            raise ValueError("Lista de vagas incompleta ou inválida")
        if isinstance(payload.get("meta"), dict) and payload["meta"].get("total", len(jobs)) != len(jobs):
            raise ValueError("Lista incompleta; não inferir encerramentos")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        with db:
            db.execute("INSERT INTO scans VALUES (?, ?, ?, ?, ?)", (company, now, "error", 0, str(exc)))
        return {"company": company, "result": "error", "error": str(exc)}
    seen = {str(j["id"]) for j in jobs}
    checked = 0
    matched = 0
    with db:
        for j in jobs:
            title = str(j.get("title") or "")
            loc = str((j.get("location") or {}).get("name") or "")
            if not candidate(title, loc):
                continue
            jid = str(j["id"])
            url = str(j.get("absolute_url") or "")
            try:
                check_url(url)
            except ValueError:
                continue
            matched += 1
            if max_checks and checked >= max_checks:
                status, why = "uncertain", "Limite opcional de validação atingido"
            else:
                status, why = assess(client, f"{api}/{jid}?questions=true", url)
                checked += 1
            db.execute("""INSERT INTO jobs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(company, external_id) DO UPDATE SET
                 title=excluded.title, location=excluded.location, url=excluded.url,
                 status=excluded.status, evidence=excluded.evidence,
                 last_seen=excluded.last_seen, checked_at=excluded.checked_at""",
                (company, jid, title, loc, url, status, why, now, now, now))
        previous = db.execute("SELECT external_id FROM jobs WHERE company=?", (company,)).fetchall()
        for (jid,) in previous:
            if jid not in seen:
                db.execute("UPDATE jobs SET status='not_listed', evidence=?, checked_at=? WHERE company=? AND external_id=?",
                           ("Ausente de listagem oficial completa; revalidar antes de candidatar", now, company, jid))
        db.execute("INSERT INTO scans VALUES (?, ?, ?, ?, ?)", (company, now, "ok", len(jobs), ""))
    return {"company": company, "result": "ok", "listed": len(jobs), "matched": matched, "checked": checked}
