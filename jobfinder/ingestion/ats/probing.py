"""Sondagem contínua das plataformas de vagas: uma fila e uma frente por plataforma.

Cada plataforma recebe no máximo um pedido por intervalo e, se recusar por excesso (429/503), só a fila dela espera.
O progresso é gravado por (empresa, plataforma), então nada do que já foi respondido precisa ser refeito.
"""
import logging
import threading
import time
from urllib.error import HTTPError

from jobfinder.infra.db import connect_wal
from jobfinder.ingestion.ats.adapters import ADAPTERS, LABEL, PROBE_ORDER
from jobfinder.ingestion.ats.sync import PROBE_INTERVAL, add_board, slug_candidates

LOGGER = logging.getLogger("jobfinder.probing")
SUBDOMAIN_ATS = ("recruitee", "gupy", "inhire", "solides")
BATCH = 50
COOLDOWN, MAX_COOLDOWN = 60, 3600

SCHEMA = """CREATE TABLE IF NOT EXISTS ats_probe_marks (
 ats TEXT NOT NULL, domain TEXT NOT NULL, probed_at REAL NOT NULL, PRIMARY KEY(ats,domain)
);"""


class Throttled(Exception):
    """A plataforma pediu para diminuir o ritmo."""


def ensure_marks(db, clock=time.time):
    """Cria a tabela e aproveita as sondagens completas do modelo antigo (as incompletas ficaram antedatadas)."""
    db.executescript(SCHEMA)
    with db:
        if db.execute("SELECT 1 FROM ats_probe_marks LIMIT 1").fetchone() is None:
            for ats in PROBE_ORDER:
                db.execute("""INSERT OR IGNORE INTO ats_probe_marks SELECT ?,domain,probed_at FROM ats_probes
                    WHERE probed_at>? AND domain NOT LIKE 'portal:%' """, (ats, clock() - 25 * 86400))


def probe_platform(client, ats, company, pause):
    """Slugs da empresa nesta plataforma, só com evidência de identidade."""
    found = []
    label = (company["domain"] or "").lower().split(".")[0]
    for slug in slug_candidates(company["name"], company["domain"]):
        if ats in SUBDOMAIN_ATS and not LABEL.match(slug):
            continue
        pause()
        try:
            raw = ADAPTERS[ats](client, slug)
        except HTTPError as exc:
            if exc.code in (429, 503):
                raise Throttled(ats) from exc
            continue
        except (OSError, ValueError, KeyError, TypeError):
            continue
        # Identidade: slug igual ao rótulo do domínio, ou URLs das vagas apontando para o domínio da empresa.
        if raw and (slug == label or any(company["domain"] in j["url"] for j in raw[:5])):
            found.append(slug)
    return found


def pending(db, ats, limit, clock=time.time):
    """Nunca sondadas primeiro (maiores antes), depois as vencidas há mais tempo."""
    return db.execute("""SELECT c.domain,c.name FROM companies c
        LEFT JOIN ats_probe_marks m ON m.ats=? AND m.domain=c.domain
        LEFT JOIN company_priority y ON y.domain=c.domain
        WHERE m.domain IS NULL OR m.probed_at<?
        ORDER BY m.probed_at IS NOT NULL,m.probed_at,COALESCE(y.priority,0),c.domain LIMIT ?""",
        (ats, clock() - PROBE_INTERVAL, limit)).fetchall()


class Lane:
    """Fila de uma plataforma, com conexão e cliente próprios."""

    def __init__(self, path, ats, client, interval=1.0, stop=None, clock=time.time):
        self.path, self.ats, self.client = path, ats, client
        self.interval, self.clock = interval, clock
        self.stop = stop or threading.Event()
        self.cooldown = 0
        self.last = 0.0

    def pause(self):
        self.stop.wait(max(0.0, self.interval - (time.monotonic() - self.last)))
        self.last = time.monotonic()

    def step(self, db):
        """Sonda um lote. Devolve quantas empresas foram concluídas."""
        done = 0
        for company in pending(db, self.ats, BATCH, self.clock):
            if self.stop.is_set():
                break
            try:
                slugs = probe_platform(self.client, self.ats, company, self.pause)
            except Throttled:
                self.cooldown = min(MAX_COOLDOWN, self.cooldown * 2 or COOLDOWN)
                LOGGER.info("%s recusou por excesso de pedidos; fila espera %d s", self.ats, self.cooldown)
                self.stop.wait(self.cooldown)
                break
            self.cooldown //= 2
            with db:
                for slug in slugs:
                    add_board(db, self.ats, slug, company["name"], company["domain"], "probe", self.clock())
                db.execute("INSERT OR REPLACE INTO ats_probe_marks VALUES(?,?,?)",
                           (self.ats, company["domain"], self.clock()))
            done += 1
        return done

    def run(self):
        db = connect_wal(self.path, timeout=60)
        try:
            while not self.stop.is_set():
                try:
                    if not self.step(db) and not self.cooldown:
                        self.stop.wait(300)
                except Exception:                  # noqa: BLE001 - uma falha não pode encerrar a fila
                    LOGGER.exception("Fila de %s falhou; tentando de novo", self.ats)
                    self.stop.wait(60)
        finally:
            db.close()


def start_lanes(path, new_client, stop):
    threads = [threading.Thread(target=Lane(path, ats, new_client(), stop=stop).run, name="sonda-" + ats, daemon=True)
               for ats in PROBE_ORDER]
    for thread in threads:
        thread.start()
    return threads


def progress(db):
    """Empresas já respondidas por plataforma."""
    return dict(db.execute("SELECT ats,count(*) FROM ats_probe_marks GROUP BY ats").fetchall())
