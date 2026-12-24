import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from jobfinder.cli import backup as backup_cli
from jobfinder.infra import backup


class BackupTests(unittest.TestCase):
    def test_copy_is_valid_and_keeps_only_seven(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dest = Path(tmp) / "users.sqlite3", Path(tmp) / "bk"
            with closing(sqlite3.connect(src)) as db:
                db.execute("PRAGMA journal_mode=WAL")
                db.execute("CREATE TABLE users(id INTEGER PRIMARY KEY, email TEXT)")
                db.execute("INSERT INTO users(email) VALUES('a@x.com')")
                db.commit()
                for day in range(10):                                   # 10 dias; ao final só os 7 mais recentes
                    last = backup.backup_once(src, dest, keep=7, now=1_800_000_000 + day * 86400)
                self.assertEqual(len(list(dest.glob("users-*.sqlite3"))), 7)
                self.assertEqual(len(list(dest.glob("*.partial"))), 0)
                db.execute("INSERT INTO users(email) VALUES('b@x.com')")   # gravação durante o backup não quebra a cópia
                db.commit()
            with closing(sqlite3.connect(last)) as copy:
                self.assertEqual(copy.execute("SELECT count(*) FROM users").fetchone()[0], 1)
            names = sorted(p.name for p in dest.glob("users-*.sqlite3"))
            self.assertEqual(names[-1], last.name)
            self.assertLess(names[0], names[-1])

    def test_failure_leaves_no_partial_file_and_cli_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "lixo.sqlite3"
            bad.write_bytes(b"isto nao e sqlite" * 100)
            with self.assertRaises(sqlite3.Error):
                backup.backup_once(bad, Path(tmp) / "bk")
            self.assertEqual(list((Path(tmp) / "bk").glob("*")), [])
            self.assertEqual(backup_cli.main(["--src", str(bad), "--dest", str(Path(tmp) / "bk")]), 1)
            self.assertEqual(backup_cli.main(["--src", str(Path(tmp) / "nao-existe"), "--dest", str(Path(tmp) / "bk")]), 0)


if __name__ == "__main__":
    unittest.main()
