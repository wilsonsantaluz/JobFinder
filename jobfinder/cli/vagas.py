"""Serviço contínuo de vagas: relê os quadros conhecidos e sonda as plataformas, sem travar as visitas."""
import json
import logging
import threading

from jobfinder.infra.http_client import DiscoveryClient
from jobfinder.ingestion import ats
from jobfinder.ingestion.ats import probing
from jobfinder.ingestion.catalog import connect, initialize

LOGGER = logging.getLogger("jobfinder.vagas")


def client():
    c = DiscoveryClient(interval=1.0)
    c.max_bytes = 25_000_000
    return c


def watch(db, path, config, seeds, boards, idle=60):
    """Sonda em frentes separadas e, nesta, relê os quadros vencidos."""
    initialize(db, config)
    ats.sync(db, client(), 0, 0, seeds)            # cria o esquema antes das frentes
    probing.ensure_marks(db)
    stop = threading.Event()
    probing.start_lanes(path, client, stop)
    try:
        while True:
            fresh = client()
            ats.discover_portal(db, fresh)
            result = ats.sync(db, fresh, boards, 0, seeds)
            result.pop("probed"), result.pop("boards_found")
            LOGGER.info("%s", json.dumps({**result, "sondadas": probing.progress(db)}, ensure_ascii=False))
            stop.wait(1 if result["scans"] == boards else idle)
    finally:
        stop.set()
