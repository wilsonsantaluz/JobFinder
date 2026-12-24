import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from jobfinder import accounts as acc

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
        for bad in ("curta", "123456", "qwerty", "1234567890", "aaaaaaaaaaaa", "x" * 300):
            with self.assertRaises(acc.AccountError):
                acc.check_password(bad)
        with self.assertRaises(acc.AccountError):
            acc.check_password("joaosilva12", "joaosilva12@x.com")
        acc.check_password("uma-senha-longa-123")
        acc.check_password("m9a2Kx")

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


class CommentTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.tmp, self.a = make(self.clock)
        self.u1, _ = self.a.register("um@x.com", "senha-bem-longa-1", "Maria Dev")
        self.u2, _ = self.a.register("dois@x.com", "senha-bem-longa-1", "João_QA")
        self.u3, _ = self.a.register("tres@x.com", "senha-bem-longa-1", "Ana Ops")
        self.u4, _ = self.a.register("quatro@x.com", "senha-bem-longa-1", "Rui Data")
    def tearDown(self):
        self.tmp.cleanup()

    def test_nickname_rules(self):
        for bad in ("ab", "x" * 25, "<script>", "admin", "ADMIN", "  ", "a@b.com", "12345678901"):
            with self.assertRaises(acc.AccountError, msg=bad):
                acc.check_nickname(bad)
        with self.assertRaises(acc.AccountError):
            self.a.register("novo@x.com", "senha-bem-longa-1", "maria dev")        # igual, sem caixa
        with self.assertRaises(acc.AccountError):
            self.a.register("novo@x.com", "senha-bem-longa-1", "Maríá-Dev")        # igual, sem acento e pontuação
        with self.assertRaises(acc.AccountError):
            self.a.set_nickname(self.u2, "Maria  Dev")
        self.a.set_nickname(self.u2, "João QA")
        self.assertEqual(self.a.user_for(self.a.create_session(self.u2))["nickname"], "João QA")

    def test_comment_content_rules(self):
        for bad in ("oi", "x" * 1001, "veja https://golpe.com", "acesse www.site.com", "meu site é golpe.io", "me chame em fulano@mail.com",
                    "zap (11) 98888-7777"):
            with self.assertRaises(acc.AccountError, msg=bad):
                self.a.add_comment(self.u1, POSTING, bad)
        cid = self.a.add_comment(self.u1, POSTING, "Processo rápido,\n\n\n\nboa conversa técnica.  ")
        got = self.a.comments_for(7)
        self.assertEqual([(c["id"], c["nickname"], c["body"]) for c in got], [(cid, "Maria Dev", "Processo rápido,\n\nboa conversa técnica.")])
        self.assertNotIn("email", got[0])
        self.assertEqual(self.a.comment_counts([7, 8]), {7: 1})

    def test_needs_nickname_ban_duplicate_and_rate_limit(self):
        with self.a.db() as db:
            db.execute("UPDATE users SET nickname='',nick_key='' WHERE id=?", (self.u3,))
        with self.assertRaises(acc.AccountError):
            self.a.add_comment(self.u3, POSTING, "sem apelido não pode")
        self.a.set_banned("dois@x.com", True)
        with self.assertRaises(acc.AccountError):
            self.a.add_comment(self.u2, POSTING, "banido não comenta")
        self.a.add_comment(self.u1, POSTING, "primeiro comentário")
        with self.assertRaises(acc.AccountError):
            self.a.add_comment(self.u1, POSTING, "primeiro comentário")
        for i in range(4):
            self.a.add_comment(self.u1, POSTING, f"comentário número {i}")
        with self.assertRaises(acc.AccountError):
            self.a.add_comment(self.u1, POSTING, "o sexto na mesma hora")

    def test_report_hides_after_three_distinct_users_and_moderation(self):
        cid = self.a.add_comment(self.u1, POSTING, "comentário polêmico")
        self.assertFalse(self.a.report_comment(self.u1, cid))                  # não denuncia o próprio
        self.assertTrue(self.a.report_comment(self.u2, cid))
        self.assertTrue(self.a.report_comment(self.u2, cid))                   # repetido não conta
        self.assertEqual(len(self.a.comments_for(7)), 1)
        self.a.report_comment(self.u3, cid)
        self.assertEqual(len(self.a.comments_for(7)), 1)
        self.a.report_comment(self.u4, cid)
        self.assertEqual(self.a.comments_for(7), [])
        self.assertEqual(self.a.comment_counts([7]), {})
        flagged = self.a.flagged()
        self.assertEqual((flagged[0]["id"], flagged[0]["reports"], flagged[0]["status"]), (cid, 3, "hidden"))
        self.assertTrue(self.a.set_comment_status(cid, "visible"))
        self.assertEqual(len(self.a.comments_for(7)), 1)
        self.assertEqual(self.a.flagged(), [])                                 # denúncias zeradas
        self.a.set_banned("um@x.com", True)
        self.assertEqual(self.a.comments_for(7), [])                           # banido some do site
        self.a.set_banned("um@x.com", False)
        self.assertTrue(self.a.set_comment_status(cid, "delete"))
        self.assertEqual(self.a.comments_for(7), [])

    def test_only_author_deletes_export_and_cascade(self):
        cid = self.a.add_comment(self.u1, POSTING, "meu comentário")
        self.assertFalse(self.a.delete_comment(self.u2, cid))
        self.assertEqual(self.a.export(self.u1)["comentarios"][0]["body"], "meu comentário")
        self.assertEqual(self.a.export(self.u1)["conta"]["nickname"], "Maria Dev")
        self.assertTrue(self.a.delete_user(self.u1, "senha-bem-longa-1"))
        self.assertEqual(self.a.comments_for(7), [])

    def test_old_database_is_migrated(self):
        path = Path(self.tmp.name) / "old.sqlite3"
        with closing(sqlite3.connect(path)) as db:
            db.executescript("CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, pw_hash TEXT NOT NULL, recovery_hash TEXT NOT NULL, created_at REAL NOT NULL, last_login REAL);"
                             "INSERT INTO users(email,pw_hash,recovery_hash,created_at) VALUES('velho@x.com','x','y',1);")
            db.commit()
        a = acc.Accounts(path, Clock())
        with a.db() as db:
            self.assertEqual(db.execute("SELECT nickname,banned FROM users").fetchone()[:], ("", 0))
        a.set_nickname(1, "Pessoa Antiga")

if __name__ == "__main__":
    unittest.main()
