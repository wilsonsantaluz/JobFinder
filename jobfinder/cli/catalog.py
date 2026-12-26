"""CLI do serviço contínuo de catálogo de empregadores."""
import argparse
import json
import logging
import time
from pathlib import Path

from jobfinder.cli.vagas import watch
from jobfinder.infra.http_client import DiscoveryClient
from jobfinder.ingestion.catalog import connect, cycle, export_csv, initialize, status
from jobfinder.ingestion.discovery import positive
from jobfinder.paths import DEFAULT_DISCOVERY_CONFIG

LOGGER = logging.getLogger("jobfinder.catalog")


def pause_after(result, idle):
    """Coleta contínua: só espera quando a rodada não teve o que fazer."""
    return 1 if result["visited"] or result["tasks_processed"] else idle


def main(argv=None):
    p = argparse.ArgumentParser(prog="jobfinder catalog", description="Continuous employer catalog expansion (no job portals, no applications).")
    p.add_argument("--db", default="jobfinder.sqlite3")
    p.add_argument("--config", default=str(DEFAULT_DISCOVERY_CONFIG))
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    sub.add_parser("status")
    exp = sub.add_parser("export")
    exp.add_argument("--output", default="companies_export.csv")
    run = sub.add_parser("run")
    run.add_argument("--once", action="store_true")
    run.add_argument("--interval", type=positive, default=900, help="espera, em segundos, quando não há nada a visitar")
    run.add_argument("--tasks", type=positive, default=20)
    run.add_argument("--visits", type=int, default=30, help="0 apenas expande catálogo")
    run.add_argument("--workers", type=positive, default=1, help="empresas visitadas ao mesmo tempo")
    run.add_argument("--page-budget", type=positive, default=6)
    run.add_argument("--revisit-hours", type=positive, default=48)
    run.add_argument("--boards", type=int, default=40, help="boards de ATS relidos por rodada (0 desliga)")
    run.add_argument("--probes", type=int, default=25, help="empresas sondadas por rodada para achar boards (0 desliga)")
    run.add_argument("--seeds", default="ats_seeds.json")
    vagas = sub.add_parser("vagas", help="relê quadros e sonda plataformas de vagas, sem visitar sites")
    vagas.add_argument("--boards", type=positive, default=40)
    vagas.add_argument("--seeds", default="ats_seeds.json")
    a = p.parse_args(argv)
    if a.command == "run" and a.visits < 0:
        p.error("--visits deve ser >= 0")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    db = connect(a.db)
    try:
        if a.command == "status":
            print(json.dumps(status(db), ensure_ascii=False, indent=2))
            return 0
        if a.command == "export":
            export_csv(db, a.output)
            print(a.output)
            return 0
        config = json.loads(Path(a.config).read_text(encoding="utf-8"))
        if a.command == "init":
            print(json.dumps({"new_companies": initialize(db, config), **status(db)}, ensure_ascii=False))
            return 0
        seeds = a.seeds if Path(a.seeds).exists() else str(Path(a.config).with_name(a.seeds))
        if a.command == "vagas":
            watch(db, a.db, config, seeds, a.boards)
            return 0
        while True:
            # Clientes novos a cada rodada: o cache de robots.txt não cresce sem limite.
            client = DiscoveryClient()
            ats_client = DiscoveryClient(interval=1.0)
            ats_client.max_bytes = 25_000_000
            result = cycle(db, client, config, a.tasks, a.visits, a.page_budget, a.revisit_hours, a.boards, a.probes, seeds, ats_client, a.workers)
            LOGGER.info("%s", json.dumps(result, ensure_ascii=False))
            if a.once:
                break
            time.sleep(pause_after(result, a.interval))
    except KeyboardInterrupt:
        LOGGER.info("Interrompido; fila persistida, leases vencidos são retomados.")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
