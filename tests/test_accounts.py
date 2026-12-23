import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
import accounts as acc

class Clock:
    def __init__(self, t=1_000_000.0):
        self.t = t
    def __call__(self):
        return self.t

def make(clock=None):
    tmp = tempfile.TemporaryDirectory()
    return tmp, acc.Accounts(Path(tmp.name) / "u.sqlite3", clock or Clock())

POSTING = {"id": 7, "title": "Backend Engineer", "company": "Acme", "location": "São Paulo, SP", "url": "https://x.com/7"}

class AccountTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.tmp, self.a = make(self.clock)
    def tearDown(self):
        self.tmp.cleanup()

    def test_password_hash_and_validation(self):
        h = acc.hash_password("uma-senha-longa-123")
        self.assertTrue(acc.verify_password("uma-senha-longa-123", h))
        self.assertFalse(acc.verify_password("outra", h))
        self.assertNotEqual(h, acc.hash_password("uma-senha-longa-123"))     # sal aleatório
        self.assertFalse(acc.verify_password("x", "lixo"))
        for bad in ("curta", "1234567890", "aaaaaaaaaaaa", "x" * 300):
            with self.assertRaises(acc.AccountError):
                acc.check_password(bad)
        with self.assertRaises(acc.AccountError):
            acc.check_password("joaosilva12", "joaosilva12@x.com")
        acc.check_password("uma-senha-longa-123")

    def test_register_login_and_duplicates(self):
        uid, code = self.a.register("  Ana@Example.COM ", "senha-bem-longa-1")
        self.assertRegex(code, r"^[A-Z2-7]{6}(-[A-Z2-7]{6}){3}$")
        self.assertEqual(self.a.authenticate("ana@example.com", "senha-bem-longa-1"), uid)
        self.assertIsNone(self.a.authenticate("ana@example.com", "errada-errada"))
        self.assertIsNone(self.a.authenticate("nao@existe.com", "senha-bem-longa-1"))
        with self.assertRaises(acc.AccountError):
            self.a.register("ANA@example.com", "outra-senha-longa-2")
        for bad in ("sem-arroba", "a@b", "@x.com", "a b@x.com", ""):
            with self.assertRaises(acc.AccountError):
                self.a.register(bad, "senha-bem-longa-1")
        with closing(sqlite3.connect(self.a.path)) as db:
            row = db.execute("SELECT pw_hash,recovery_hash FROM users").fetchone()
        self.assertNotIn("senha-bem-longa-1", row[0])
        self.assertNotIn(acc.norm_code(code), row[1])               # só o hash do código

    def test_sessions_expire_and_end(self):
        uid, _ = self.a.register("a@x.com", "senha-bem-longa-1")
        token = self.a.create_session(uid)
        self.assertEqual(self.a.user_for(token)["email"], "a@x.com")
        self.assertIsNone(self.a.user_for("token-invalido"))
        self.assertIsNone(self.a.user_for(""))
        with closing(sqlite3.connect(self.a.path)) as db:
            stored = db.execute("SELECT token_hash FROM sessions").fetchone()[0]
        self.assertNotEqual(stored, token)                           # token nunca em claro
        self.clock.t += acc.SESSION_DAYS * 86400 + 1
        self.assertIsNone(self.a.user_for(token))
        self.clock.t = 1_000_000.0
        self.a.end_session(token)
        self.assertIsNone(self.a.user_for(token))

    def test_recovery_rotates_code_and_kills_sessions(self):
        uid, code = self.a.register("a@x.com", "senha-bem-longa-1")
        token = self.a.create_session(uid)
        self.assertIsNone(self.a.recover("a@x.com", "AAAAAA-AAAAAA-AAAAAA-AAAAAA", "nova-senha-longa-9"))
        self.assertIsNone(self.a.recover("outro@x.com", code, "nova-senha-longa-9"))
        with self.assertRaises(acc.AccountError):
            self.a.recover("a@x.com", code, "curta")
        got_uid, new_code = self.a.recover("a@x.com", code.lower().replace("-", " "), "nova-senha-longa-9")
        self.assertEqual(got_uid, uid)
        self.assertNotEqual(new_code, code)
        self.assertIsNone(self.a.user_for(token))                    # sessões antigas caem
        self.assertIsNone(self.a.authenticate("a@x.com", "senha-bem-longa-1"))
        self.assertEqual(self.a.authenticate("a@x.com", "nova-senha-longa-9"), uid)
        self.assertIsNone(self.a.recover("a@x.com", code, "outra-senha-longa-3"))   # código antigo morreu

    def test_csrf(self):
        uid, _ = self.a.register("a@x.com", "senha-bem-longa-1")
        t1, t2 = self.a.create_session(uid), self.a.create_session(uid)
        c1 = self.a.csrf_for_session(t1)
        self.assertTrue(self.a.csrf_valid(c1, t1))
        self.assertFalse(self.a.csrf_valid(c1, t2))
        self.assertFalse(self.a.csrf_valid("", t1))
        anon = self.a.csrf_anonymous()
        self.assertTrue(self.a.csrf_valid(anon))
        self.assertFalse(self.a.csrf_valid(anon, t1))                # token anônimo não vale em sessão
        self.assertFalse(self.a.csrf_valid("123.abc"))
        self.assertFalse(self.a.csrf_valid("x.y"))
        self.clock.t += 7 * 3600
        self.assertFalse(self.a.csrf_valid(anon))                    # expira

    def test_history_applied_export_and_delete(self):
        uid, _ = self.a.register("a@x.com", "senha-bem-longa-1")
        other, _ = self.a.register("b@x.com", "senha-bem-longa-2")
        self.a.record_view(uid, POSTING)
        self.clock.t += 10
        self.a.record_view(uid, POSTING)
        self.a.record_click(uid, {**POSTING, "id": 8})
        self.a.record_view(other, POSTING)
        self.assertEqual(self.a.visit(uid, 7)["views"], 2)
        self.assertEqual(self.a.counts(uid), {"viewed": 2, "opened": 1, "applied": 0})
        self.assertFalse(self.a.set_applied(uid, 999, True))          # não marca vaga nunca vista
        self.assertTrue(self.a.set_applied(uid, 7, True))
        self.assertFalse(self.a.set_applied(other, 8, True))          # nem a de outro usuário
        rows, total = self.a.history(uid, applied_only=True)
        self.assertEqual((total, rows[0]["posting_id"]), (1, 7))
        self.assertEqual(self.a.history(uid)[1], 2)
        self.assertEqual(self.a.seen_ids(uid, [7, 8, 9]), {7, 8})
        self.a.set_applied(uid, 7, False)
        self.assertEqual(self.a.counts(uid)["applied"], 0)
        dump = self.a.export(uid)
        self.assertEqual(dump["conta"]["email"], "a@x.com")
        self.assertNotIn("pw_hash", str(dump))
        self.assertEqual(len(dump["historico"]), 2)
        token = self.a.create_session(uid)
        self.assertFalse(self.a.delete_user(uid, "senha-errada-aaaa"))
        self.assertTrue(self.a.delete_user(uid, "senha-bem-longa-1"))
        self.assertIsNone(self.a.user_for(token))
        self.assertEqual(self.a.history(uid)[1], 0)
        self.assertEqual(self.a.history(other)[1], 1)                 # histórico alheio intacto

class LimiterTests(unittest.TestCase):
    def test_sliding_window(self):
        lim = acc.SlidingLimiter(2, 10)
        self.assertTrue(lim.allow("k", 0)); self.assertTrue(lim.allow("k", 1))
        self.assertFalse(lim.allow("k", 2))
        self.assertTrue(lim.allow("k", 11))
        self.assertTrue(lim.check("outro", 2))

if __name__ == "__main__":
    unittest.main()
