"""Utilitários de conexão SQLite (somente leitura e WAL)."""
import sqlite3
from pathlib import Path


def readonly(path, timeout=5):
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    db = sqlite3.connect(uri, uri=True, timeout=timeout)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA query_only=ON")
    return db


def connect_wal(path, timeout=30, check_same_thread=True):
    db = sqlite3.connect(path, timeout=timeout, check_same_thread=check_same_thread)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA foreign_keys=ON")
    return db
