"""CLIs de descoberta avulsa company-first e do coletor Greenhouse legado."""
import argparse
import json
import sqlite3
from pathlib import Path

from jobfinder.infra.http_client import Client, DiscoveryClient
from jobfinder.ingestion.discovery import positive, run_discovery
from jobfinder.ingestion.legacy_greenhouse import SCHEMA, scan_board, utcnow
from jobfinder.paths import DEFAULT_COMPANIES_CONFIG, DEFAULT_DISCOVERY_CONFIG


def main(argv=None):
    p = argparse.ArgumentParser(prog="jobfinder discover", description="Company-first discovery and persistent evidence.")
    p.add_argument("--config", default=str(DEFAULT_DISCOVERY_CONFIG))
    p.add_argument("--db", default="jobfinder.sqlite3")
    p.add_argument("--report", default="discovery_report.json")
    p.add_argument("--limit", type=positive, default=30)
    p.add_argument("--page-budget", type=positive, default=6)
    p.add_argument("--scan-greenhouse", action="store_true", help="Coleta boards descobertos nesta rodada")
    a = p.parse_args(argv)
    config = json.loads(Path(a.config).read_text(encoding="utf-8"))
    client = DiscoveryClient()
    with sqlite3.connect(a.db) as db:
        report = run_discovery(db, client, config, a.limit, a.page_budget)
        if a.scan_greenhouse:
            report["board_scans"] = []
            for source in db.execute("""SELECT c.name,s.url,s.board FROM career_sources s JOIN companies c USING(domain)
                  WHERE s.adapter='greenhouse' AND s.last_seen >= (SELECT started_at FROM discovery_runs WHERE id=?)""", (report["run_id"],)).fetchall():
                report["board_scans"].append(scan_board(db, client, {"company": source["name"], "careers_url": source["url"], "board": source["board"], "adapter": "greenhouse"}))
    Path(a.report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k not in ("native_jobs", "observations", "visits")}, ensure_ascii=False))
    return 0


def legacy_main(argv=None):
    parser = argparse.ArgumentParser(prog="jobfinder legacy-scan", description="JobFinder: coleta conservadora Greenhouse legada (v0.1).")
    parser.add_argument("--catalog", default=str(DEFAULT_COMPANIES_CONFIG))
    parser.add_argument("--db", default="jobfinder.sqlite3")
    parser.add_argument("--report", default="report.json")
    parser.add_argument("--max-checks", type=int, default=0, help="0 = sem limite por empresa")
    args = parser.parse_args(argv)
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
