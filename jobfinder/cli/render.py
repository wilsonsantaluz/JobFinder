"""CLI do job noturno de renderização (Chromium + IA opcional) e utilitários de IA."""
import argparse
import json
import logging
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from jobfinder.infra.http_client import DiscoveryClient
from jobfinder.infra.llm import LlmClient, LlmError, load_llm_config
from jobfinder.infra.llm_ledger import LlmLedger, usage_report
from jobfinder.ingestion.catalog import connect
from jobfinder.ingestion.discovery import positive
from jobfinder.ingestion.rendering import render_status, run_render

LOGGER = logging.getLogger("jobfinder.render")


def seconds_until(now, hhmm):
    """Segundos até o próximo HH:MM (UTC) a partir de `now` (epoch)."""
    hour, minute = (int(x) for x in hhmm.split(":"))
    current = datetime.fromtimestamp(now, timezone.utc)
    target = current.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= current:
        target += timedelta(days=1)
    return (target - current).total_seconds()


def hhmm(value):
    try:
        hour, minute = (int(x) for x in value.split(":"))
        if not (0 <= hour < 24 and 0 <= minute < 60):
            raise ValueError
    except ValueError:
        raise argparse.ArgumentTypeError("use HH:MM (UTC)") from None
    return value


class HostPacer:
    """No mínimo `interval` segundos entre navegações ao mesmo host (educação com os sites)."""

    def __init__(self, interval=2.0, sleep=time.sleep, clock=time.monotonic):
        self.interval, self.sleep, self.clock, self.last = interval, sleep, clock, {}

    def __call__(self, url):
        host = urlsplit(url).hostname or ""
        wait = self.interval - (self.clock() - self.last.get(host, -1e9))
        if wait > 0:
            self.sleep(wait)
        self.last[host] = self.clock()


def build_llm(db, path):
    config = load_llm_config(path) if path and Path(path).exists() else None
    return LlmClient(config, LlmLedger(db)) if config else None


def run_night(db, a):
    from jobfinder.cli.render_browser import PlaywrightRenderer       # só aqui: exige playwright instalado
    llm = build_llm(db, a.llm_file)
    LOGGER.info("IA %s", "ligada (" + ", ".join(p["name"] for p in llm.providers) + ")" if llm else "desligada (sem llm.json)")
    renderer = PlaywrightRenderer()
    try:
        deadline = time.time() + a.max_minutes * 60
        report = run_render(db, DiscoveryClient(), renderer, llm, a.limit, deadline, pace=HostPacer())
    finally:
        renderer.close()
    if llm:
        use = usage_report(db, llm.daily_calls)
        report["ai"] = {"calls_today": use["calls"], "budget": use["budget"], "remaining": use["remaining"], "errors_today": use["errors"]}
    LOGGER.info("%s", json.dumps(report, ensure_ascii=False))
    return report


def main(argv=None):
    p = argparse.ArgumentParser(prog="jobfinder render", description="Job noturno: renderiza páginas de carreiras com JavaScript e extrai vagas.")
    p.add_argument("--db", default="jobfinder.sqlite3")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    run = sub.add_parser("run")
    run.add_argument("--once", action="store_true", help="roda agora e sai (padrão: espera o horário --at-utc todo dia)")
    run.add_argument("--at-utc", type=hhmm, default="06:00", help="horário diário em UTC (06:00 = 03:00 em Brasília)")
    run.add_argument("--limit", type=positive, default=150, help="empresas por noite")
    run.add_argument("--max-minutes", type=positive, default=120)
    run.add_argument("--llm-file", default="", help="JSON de provedores de IA; ausente = só camadas determinísticas")
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    db = connect(a.db)
    try:
        if a.command == "status":
            print(json.dumps(render_status(db), ensure_ascii=False, indent=2))
            return 0
        while True:
            if not a.once:
                wait = seconds_until(time.time(), a.at_utc)
                LOGGER.info("Próxima execução às %s UTC (em %.1f h)", a.at_utc, wait / 3600)
                time.sleep(wait)
            run_night(db, a)
            if a.once:
                return 0
    except KeyboardInterrupt:
        LOGGER.info("Interrompido.")
    finally:
        db.close()
    return 0


def llm_main(argv=None):
    p = argparse.ArgumentParser(prog="jobfinder llm", description="Testa e inspeciona a integração de IA (sem expor chaves).")
    p.add_argument("--db", default="jobfinder.sqlite3")
    p.add_argument("--llm-file", default="llm.json")
    p.add_argument("command", choices=["test", "usage"])
    a = p.parse_args(argv)
    db = connect(a.db)
    try:
        if a.command == "usage":
            config = load_llm_config(a.llm_file) if Path(a.llm_file).exists() else None
            print(json.dumps(usage_report(db, config["daily_calls"] if config else None), ensure_ascii=False, indent=2))
            return 0
        config = load_llm_config(a.llm_file)
        if not config:
            print("llm.json ausente ou inválido")
            return 1
        ok = True
        for provider in config["providers"]:
            client = LlmClient({**config, "providers": [provider]}, LlmLedger(db))
            started = time.time()
            try:
                client.chat_json('Responda somente com JSON {"ok": true}.', "ping", max_tokens=50)
                print(f"{provider['name']} ({provider['model']}): OK em {time.time() - started:.1f}s")
            except LlmError as exc:
                ok = False
                print(f"{provider['name']} ({provider['model']}): FALHOU - {str(exc)[:200]}")
        return 0 if ok else 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
