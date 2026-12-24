"""Backup consistente de bancos SQLite usando a API nativa de backup e integrity_check."""
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

PREFIX = "users-"


def backup_once(src, dest, keep=7, now=None):
    src, dest = Path(src), Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    stamp = datetime.fromtimestamp(time.time() if now is None else now).strftime("%Y%m%d-%H%M%S")
    target = dest / f"{PREFIX}{stamp}.sqlite3"
    partial = target.with_suffix(".partial")
    try:
        with closing(sqlite3.connect(f"file:{src.as_posix()}?mode=ro", uri=True, timeout=30)) as s, closing(sqlite3.connect(partial)) as d:
            s.backup(d)
            if d.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("integrity_check falhou na cópia")
        partial.replace(target)
    except (sqlite3.Error, OSError):
        partial.unlink(missing_ok=True)
        raise
    for old in sorted(dest.glob(f"{PREFIX}*.sqlite3"))[:-keep]:
        old.unlink(missing_ok=True)
    return target
