"""JobFinder: coleta conservadora de vagas de fontes oficiais. Python 3.11+."""
import argparse
import html
import json
from http.client import IncompleteRead
import re
import sqlite3
import time
import unicodedata
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser

# Domínios excluídos (vazio por decisão do proprietário em 2026-12-23; robots.txt e limites por host continuam valendo).
BLOCKED = ()
USER_AGENT = "JobFinder/0.2 (+https://jobfinder.wrluz.com; job search crawler)"
CLOSED = (
    "esta vaga nao aceita mais candidaturas", "vaga encerrada",
    "nao estamos mais aceitando candidaturas", "no longer accepting applications",
    "this job is no longer available", "job is no longer open",
    "this position has been filled", "job not found",
)

def norm(value):
    return "".join(c for c in unicodedata.normalize("NFKD", str(value).casefold())
                   if not unicodedata.combining(c))

def check_url(url):
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    if parsed.scheme != "https" or not host or parsed.username or parsed.password:
        raise ValueError("URL HTTPS válida necessária")
    if any(word in norm(host) for word in BLOCKED):
        raise ValueError("Domínio excluído: " + host)
    return host

class GuardedRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)

class Client:
    max_bytes = 5_000_000

    def __init__(self, interval=1.0):
        self.opener = build_opener(GuardedRedirect())
        self.interval = interval
        self.last_request = {}
        self.robots = {}

    def get(self, url):
        host = check_url(url)
        delay = self.interval - (time.monotonic() - self.last_request.get(host, 0))
        if delay > 0:
            time.sleep(delay)
        self.last_request[host] = time.monotonic()
        req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
        with self.opener.open(req, timeout=20) as response:
            check_url(response.url)
            try:
                raw = response.read(self.max_bytes + 1)
            except IncompleteRead as exc:
                raise OSError("Resposta truncada pelo servidor") from exc
            if len(raw) > self.max_bytes:
                raise ValueError("Resposta excede limite de tamanho")
            return raw.decode("utf-8", errors="replace"), response.url

    def json(self, url):
        raw, _ = self.get(url)
        return json.loads(raw)

    def page(self, url):
        host = check_url(url)
        if host not in self.robots:
            parser = RobotFileParser()
            try:
                raw, _ = self.get("https://" + host + "/robots.txt")
                parser.parse(raw.splitlines())
            except HTTPError as exc:
                if exc.code != 404:
                    raise
                parser.parse([])
            self.robots[host] = parser
        if not self.robots[host].can_fetch("JobFinder", url):
            raise PermissionError("robots.txt não permite a coleta desta página")
        return self.get(url)

class PageEvidence(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden = 0
        self.text = []
        self.fields = set()
        self.submit = False

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if tag in ("script", "style", "template"):
            self.hidden += 1
        if self.hidden:
            return
        if tag == "input" and "disabled" not in data:
            field = (data.get("name") or data.get("id") or "").lower()
            if field:
                self.fields.add(field)
        if tag in ("button", "input") and data.get("type") == "submit" and "disabled" not in data:
            self.submit = True

    def handle_endtag(self, tag):
        if tag in ("script", "style", "template") and self.hidden:
            self.hidden -= 1

    def handle_data(self, data):
        if not self.hidden:
            self.text.append(data)

def classify_application(markup):
    page = PageEvidence()
    page.feed(markup)
    visible = norm(" ".join(page.text))
    if any(marker in visible for marker in CLOSED):
        return "closed", "Mensagem explícita de encerramento"
    # Evidência conservadora: não confundir botão genérico ou login com formulário.
    email = any("email" in field for field in page.fields)
    resume = any(any(word in field for word in ("resume", "curriculum", "curriculo", "cv"))
                 for field in page.fields)
    if page.submit and email and resume:
        return "confirmed", "Campos de e-mail e currículo e botão de envio presentes no HTML"
    return "uncertain", "Formulário não verificável no HTML estático"

ROLE = re.compile(r"\b(software|developer|desenvolvedor[a]?|engenheir[oa] de dados|data engineer|data scientist|"
                  r"analista de sistemas|backend|back.end|full.stack|frontend|front.end|"
                  r"tech lead|arquiteto|arquitet[oa] de solucoes|devops|machine learning|"
                  r"engenheir[oa] de software|staff engineer|programador|platform engineer)\b", re.I)

def candidate(title, location):
    t = norm(title)
    loc = norm(location)
    if any(w in t for w in ("banco de talentos", "talent pool", "estagio", "internship")):
        return False
    if not ROLE.search(t):
        return False
    # localização ambígua não é eliminatória; relatório exibe o texto original
    if any(w in loc for w in ("united states", "canada", "united kingdom", "portugal", "mexico", "colombia", "argentina")) and not any(w in loc for w in ("brasil", "brazil")):
        return False
    return True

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

def utcnow():
    return datetime.now(timezone.utc).isoformat()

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

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", default="companies.json")
    parser.add_argument("--db", default="jobfinder.sqlite3")
    parser.add_argument("--report", default="report.json")
    parser.add_argument("--max-checks", type=int, default=0, help="0 = sem limite por empresa")
    args = parser.parse_args()
    sources = json.loads(Path(args.catalog).read_text(encoding="utf-8"))
    client = Client()
    with sqlite3.connect(args.db) as db:
        db.row_factory = sqlite3.Row
        db.executescript(SCHEMA)
        scans = []
        for source in sources:
            try:
                result = scan_board(db, client, source, args.max_checks)
            except (ValueError, KeyError, TypeError) as exc:
                result = {"company": source.get("company"), "result": "error", "error": str(exc)}
            scans.append(result)
            print(json.dumps(result, ensure_ascii=False))
        # Quando uma fonte falha hoje, seus estados históricos não são resultados atuais.
        healthy = {item["company"] for item in scans if item["result"] == "ok"}
        rows = [dict(row) for row in db.execute("SELECT * FROM jobs ORDER BY last_seen DESC, company, title")]
        current = [row for row in rows if row["company"] in healthy]
        report = {"generated_at": utcnow(), "scans": scans,
                  "confirmed": [r for r in current if r["status"] == "confirmed"],
                  "uncertain": [r for r in current if r["status"] == "uncertain"],
                  "closed_or_not_listed": [r for r in current if r["status"] in ("closed", "not_listed")],
                  "stale": [r for r in rows if r["company"] not in healthy]}
    Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Relatório: {args.report}")
    return int(any(item["result"] == "error" for item in scans))

if __name__ == "__main__":
    raise SystemExit(main())
