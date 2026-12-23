"""Backup diário do banco de contas (users.sqlite3) com a API de backup do SQLite, mantendo os N mais recentes.

Cópia consistente mesmo com o site gravando (WAL). Cada arquivo é verificado com integrity_check antes de valer;
se falhar, é descartado e o erro aparece no log. Uso: python backup.py --src ... --dest ... --every 86400 --keep 7
"""
import argparse
import sqlite3
import sys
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


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--src", default="/var/lib/jobfinder/users.sqlite3")
    p.add_argument("--dest", default="/backups")
    p.add_argument("--keep", type=int, default=7)
    p.add_argument("--every", type=int, default=0, help="segundos entre backups; 0 = roda uma vez e sai")
    a = p.parse_args(argv)
    while True:
        try:
            if Path(a.src).exists():
                print("backup ok:", backup_once(a.src, a.dest, a.keep), flush=True)
            else:
                print("sem banco de contas ainda; nada a copiar", flush=True)
        except (sqlite3.Error, OSError) as exc:
            print("BACKUP FALHOU:", exc, file=sys.stderr, flush=True)
            if not a.every:
                return 1
        if not a.every:
            return 0
        time.sleep(a.every)


if __name__ == "__main__":
    sys.exit(main())
