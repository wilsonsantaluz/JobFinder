"""CLI de backup diário do banco SQLite de contas (users.sqlite3)."""
import argparse
import sqlite3
import sys
import time
from pathlib import Path

from jobfinder.infra.backup import backup_once


def main(argv=None):
    p = argparse.ArgumentParser(prog="jobfinder backup", description="Backup diário do banco de contas (users.sqlite3) mantendo os N mais recentes.")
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
    raise SystemExit(main())
