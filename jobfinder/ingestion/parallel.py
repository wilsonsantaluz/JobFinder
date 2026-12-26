"""Visita várias empresas ao mesmo tempo sobre o mesmo banco SQLite.

Cada frente tem sua conexão (em autocommit, para nunca segurar a escrita enquanto espera um site) e seu cliente HTTP.
Cada empresa é um domínio diferente e a visita só lê o próprio domínio, então o limite por host continua valendo.
"""
import logging
import threading
from concurrent.futures import ThreadPoolExecutor

from jobfinder.infra.db import connect_wal
from jobfinder.ingestion.discovery import observe, utcnow, visit_company

LOGGER = logging.getLogger("jobfinder.parallel")


def database_path(db):
    """Arquivo do banco da conexão; vazio para banco em memória."""
    return db.execute("PRAGMA database_list").fetchone()[2]


def visit_parallel(path, rows, run, page_budget, workers, new_client):
    """Devolve um resumo por empresa. Falha inesperada em uma não derruba as outras."""
    local, opened = threading.local(), []

    def visit(company):
        if not hasattr(local, "db"):
            # check_same_thread=False só para fechar no fim; cada conexão é usada por uma única frente.
            local.db = connect_wal(path, timeout=60, check_same_thread=False)
            local.db.isolation_level = None
            local.client = new_client()
            opened.append(local.db)
        try:
            return visit_company(local.db, local.client, run, company, page_budget)
        except Exception as exc:                  # noqa: BLE001 - a página é de terceiros e pode ser qualquer coisa
            LOGGER.warning("Visita a %s falhou: %s", company["domain"], exc)
            # Marca como visitada para não travar a fila repetindo a mesma falha.
            observe(local.db, run, company["domain"], company["homepage"], "page", "error", exc)
            local.db.execute("UPDATE companies SET last_checked=?,state='unreachable' WHERE domain=?",
                             (utcnow(), company["domain"]))
            return {"domain": company["domain"], "state": "unreachable", "sources": 0, "native_jobs": 0, "pages": 0}

    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            return list(pool.map(visit, rows))
    finally:
        for db in opened:
            db.close()
