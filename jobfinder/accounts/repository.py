"""Contas de usuário, sessões e histórico de vagas. Somente biblioteca padrão.

Banco separado (users.sqlite3), gravado apenas pelo processo do site público.
"""
import hashlib
import hmac
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from jobfinder.accounts.security import (
    AccountError,
    COMMENT_MAX,
    COMMENT_MIN,
    MAX_PASSWORD,
    REPORTS_TO_HIDE,
    SESSION_DAYS,
    _DUMMY,
    check_nickname,
    check_password,
    clean_comment,
    hash_password,
    new_recovery_code,
    norm_code,
    normalize_email,
    sha,
    verify_password,
)
from jobfinder.accounts.profile import PROFILE_SCHEMA, get_profile
from jobfinder.infra.rate_limit import SlidingLimiter

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users (
 id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE, pw_hash TEXT NOT NULL, recovery_hash TEXT NOT NULL,
 created_at REAL NOT NULL, last_login REAL,
 nickname TEXT NOT NULL DEFAULT '', nick_key TEXT NOT NULL DEFAULT '', banned INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sessions (
 token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 created_at REAL NOT NULL, expires_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
CREATE TABLE IF NOT EXISTS visits (
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, posting_id INTEGER NOT NULL,
 title TEXT NOT NULL, company TEXT NOT NULL, location TEXT NOT NULL DEFAULT '', url TEXT NOT NULL,
 first_view REAL NOT NULL, last_view REAL NOT NULL, views INTEGER NOT NULL DEFAULT 1,
 clicked_at REAL, clicks INTEGER NOT NULL DEFAULT 0, applied_at REAL,
 PRIMARY KEY(user_id, posting_id)
);
CREATE INDEX IF NOT EXISTS idx_visits_recent ON visits(user_id, last_view DESC);
CREATE TABLE IF NOT EXISTS comments (
 id INTEGER PRIMARY KEY, posting_id INTEGER NOT NULL, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 job_title TEXT NOT NULL, company TEXT NOT NULL, body TEXT NOT NULL, created_at REAL NOT NULL,
 status TEXT NOT NULL DEFAULT 'visible'
);
CREATE INDEX IF NOT EXISTS idx_comments_posting ON comments(posting_id, status, created_at);
CREATE TABLE IF NOT EXISTS reports (
 comment_id INTEGER NOT NULL REFERENCES comments(id) ON DELETE CASCADE, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 reason TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL, PRIMARY KEY(comment_id, user_id)
);
"""
MIGRATIONS = (("nickname", "TEXT NOT NULL DEFAULT ''"), ("nick_key", "TEXT NOT NULL DEFAULT ''"), ("banned", "INTEGER NOT NULL DEFAULT 0"))


class Accounts:
    def __init__(self, path, clock=time.time, register_per_hour=10):
        self.path, self.clock = str(path), clock
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self.db() as db:
            db.executescript(SCHEMA + PROFILE_SCHEMA)
            have = {r[1] for r in db.execute("PRAGMA table_info(users)")}
            for col, decl in MIGRATIONS:
                if col not in have:
                    db.execute(f"ALTER TABLE users ADD COLUMN {col} {decl}")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_nick ON users(nick_key) WHERE nick_key!=''")
            row = db.execute("SELECT value FROM meta WHERE key='csrf_secret'").fetchone()
            if row is None:
                db.execute("INSERT INTO meta VALUES('csrf_secret',?)", (secrets.token_hex(32),))
                row = db.execute("SELECT value FROM meta WHERE key='csrf_secret'").fetchone()
            self.secret = row[0].encode()
        self.login_ip = SlidingLimiter(15, 600)
        self.login_email = SlidingLimiter(8, 900)
        self.register_ip = SlidingLimiter(register_per_hour, 3600)
        self.recover_ip = SlidingLimiter(8, 3600)
        self.recover_email = SlidingLimiter(5, 3600)
        self.comment_hour = SlidingLimiter(5, 3600)
        self.comment_day = SlidingLimiter(20, 86400)
        self.report_hour = SlidingLimiter(20, 3600)

    @contextmanager
    def db(self):
        conn = self.connect()
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA journal_mode=WAL")
        return db

    # ------------------------------------------------------------- cadastro e login
    def register(self, email, password, nickname=""):
        email = normalize_email(email)
        check_password(password, email)
        nick, key = check_nickname(nickname) if nickname else ("", "")
        code = new_recovery_code()
        now = self.clock()
        db = self.connect()
        try:
            with db:
                cur = db.execute("INSERT INTO users(email,pw_hash,recovery_hash,created_at,nickname,nick_key) VALUES(?,?,?,?,?,?)",
                                 (email, hash_password(password), sha(norm_code(code)), now, nick, key))
        except sqlite3.IntegrityError as exc:
            if "nick" in str(exc):
                raise AccountError("Este apelido já está em uso. Escolha outro.") from None
            raise AccountError("Este e-mail já está cadastrado. Tente entrar.") from None
        finally:
            db.close()
        return cur.lastrowid, code

    def authenticate(self, email, password):
        """Retorna user_id ou None. Executa o hash mesmo se o e-mail não existe (tempo uniforme)."""
        email = (email or "").strip().lower()
        with self.db() as db:
            row = db.execute("SELECT id,pw_hash FROM users WHERE email=?", (email,)).fetchone()
        ok = verify_password(password[:MAX_PASSWORD], row["pw_hash"] if row else _DUMMY)
        if not (row and ok):
            return None
        with self.db() as db:
            db.execute("UPDATE users SET last_login=? WHERE id=?", (self.clock(), row["id"]))
        return row["id"]

    def recover(self, email, code, new_password):
        """Troca a senha com o código de recuperação e gira o código. Retorna (user_id, novo_código) ou None."""
        email = (email or "").strip().lower()
        with self.db() as db:
            row = db.execute("SELECT id,recovery_hash FROM users WHERE email=?", (email,)).fetchone()
        valid = bool(row) and hmac.compare_digest(row["recovery_hash"], sha(norm_code(code)))
        if not valid:
            return None
        check_password(new_password, email)
        new_code = new_recovery_code()
        with self.db() as db:
            with db:
                db.execute("UPDATE users SET pw_hash=?,recovery_hash=? WHERE id=?",
                           (hash_password(new_password), sha(norm_code(new_code)), row["id"]))
                db.execute("DELETE FROM sessions WHERE user_id=?", (row["id"],))      # derruba sessões antigas
        return row["id"], new_code

    # ---------------------------------------------------------------------- sessões
    def create_session(self, user_id):
        token = secrets.token_urlsafe(32)
        now = self.clock()
        with self.db() as db:
            db.execute("INSERT INTO sessions VALUES(?,?,?,?)", (sha(token), user_id, now, now + SESSION_DAYS * 86400))
            db.execute("DELETE FROM sessions WHERE expires_at<?", (now,))
        return token

    def user_for(self, token):
        if not token or len(token) > 100:
            return None
        with self.db() as db:
            row = db.execute("""SELECT u.id,u.email,u.nickname,u.banned FROM sessions s JOIN users u ON u.id=s.user_id
                                WHERE s.token_hash=? AND s.expires_at>?""", (sha(token), self.clock())).fetchone()
        return dict(row) if row else None

    def end_session(self, token):
        with self.db() as db:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (sha(token or ""),))

    # -------------------------------------------------------------------------- CSRF
    def csrf_for_session(self, token):
        return hmac.new(self.secret, b"s:" + sha(token).encode(), hashlib.sha256).hexdigest()[:40]

    def csrf_anonymous(self, now=None):
        stamp = str(int(self.clock() if now is None else now))
        return stamp + "." + hmac.new(self.secret, b"a:" + stamp.encode(), hashlib.sha256).hexdigest()[:40]

    def csrf_valid(self, value, session_token=None, now=None):
        value = value or ""
        if session_token:
            return hmac.compare_digest(value, self.csrf_for_session(session_token))
        stamp, _, sig = value.partition(".")
        if not stamp.isdigit():
            return False
        age = (self.clock() if now is None else now) - int(stamp)
        good = hmac.new(self.secret, b"a:" + stamp.encode(), hashlib.sha256).hexdigest()[:40]
        return 0 <= age <= 6 * 3600 and hmac.compare_digest(sig, good)

    # ---------------------------------------------------------------------- histórico
    def record_view(self, user_id, posting):
        now = self.clock()
        with self.db() as db:
            db.execute("""INSERT INTO visits(user_id,posting_id,title,company,location,url,first_view,last_view)
                VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(user_id,posting_id) DO UPDATE SET
                 last_view=excluded.last_view, views=views+1, title=excluded.title, company=excluded.company,
                 location=excluded.location, url=excluded.url""",
                (user_id, posting["id"], posting["title"][:300], posting["company"][:200], posting["location"][:300], posting["url"], now, now))

    def record_click(self, user_id, posting):
        self.record_view(user_id, posting)
        with self.db() as db:
            db.execute("UPDATE visits SET clicked_at=?,clicks=clicks+1 WHERE user_id=? AND posting_id=?",
                       (self.clock(), user_id, posting["id"]))

    def set_applied(self, user_id, posting_id, applied):
        with self.db() as db:
            cur = db.execute("UPDATE visits SET applied_at=? WHERE user_id=? AND posting_id=?",
                             (self.clock() if applied else None, user_id, posting_id))
            return cur.rowcount == 1

    def seen_ids(self, user_id, posting_ids):
        if not posting_ids:
            return set()
        marks = ",".join("?" for _ in posting_ids)
        with self.db() as db:
            return {r[0] for r in db.execute(f"SELECT posting_id FROM visits WHERE user_id=? AND posting_id IN ({marks})", [user_id, *posting_ids])}

    def visit(self, user_id, posting_id):
        with self.db() as db:
            row = db.execute("SELECT * FROM visits WHERE user_id=? AND posting_id=?", (user_id, posting_id)).fetchone()
        return dict(row) if row else None

    def history(self, user_id, applied_only=False, limit=25, offset=0):
        where = " AND applied_at IS NOT NULL" if applied_only else ""
        with self.db() as db:
            total = db.execute(f"SELECT count(*) FROM visits WHERE user_id=?{where}", (user_id,)).fetchone()[0]
            rows = db.execute(f"SELECT * FROM visits WHERE user_id=?{where} ORDER BY last_view DESC LIMIT ? OFFSET ?",
                              (user_id, limit, offset)).fetchall()
        return [dict(r) for r in rows], total

    def counts(self, user_id):
        with self.db() as db:
            return dict(zip(("viewed", "opened", "applied"), db.execute(
                "SELECT count(*),count(clicked_at),count(applied_at) FROM visits WHERE user_id=?", (user_id,)).fetchone()))

    # --------------------------------------------------------------- apelido e comentários
    def set_nickname(self, user_id, nickname):
        nick, key = check_nickname(nickname)
        try:
            with self.db() as db:
                db.execute("UPDATE users SET nickname=?,nick_key=? WHERE id=?", (nick, key, user_id))
        except sqlite3.IntegrityError:
            raise AccountError("Este apelido já está em uso. Escolha outro.") from None

    def add_comment(self, user_id, posting, body, now=None):
        body = clean_comment(body)
        with self.db() as db:
            user = db.execute("SELECT nickname,banned FROM users WHERE id=?", (user_id,)).fetchone()
        if user is None:
            raise AccountError("Faça login para comentar.")
        if user["banned"]:
            raise AccountError("Sua conta não pode publicar comentários.")
        if not user["nickname"]:
            raise AccountError("Defina um apelido público em 'Minha conta' antes de comentar.")
        if not (self.comment_hour.check(user_id) and self.comment_day.check(user_id)):
            raise AccountError("Você comentou muito em pouco tempo. Tente novamente mais tarde.")
        with self.db() as db:
            dup = db.execute("SELECT 1 FROM comments WHERE user_id=? AND posting_id=? AND body=?", (user_id, posting["id"], body)).fetchone()
            if dup:
                raise AccountError("Você já publicou este comentário.")
            cur = db.execute("INSERT INTO comments(posting_id,user_id,job_title,company,body,created_at) VALUES(?,?,?,?,?,?)",
                             (posting["id"], user_id, posting["title"][:300], posting["company"][:200], body, self.clock() if now is None else now))
        self.comment_hour.hit(user_id)
        self.comment_day.hit(user_id)
        return cur.lastrowid

    def comments_for(self, posting_id, limit=50):
        with self.db() as db:
            rows = db.execute("""SELECT c.id,c.user_id,c.body,c.created_at,u.nickname FROM comments c JOIN users u ON u.id=c.user_id
                WHERE c.posting_id=? AND c.status='visible' AND u.banned=0 ORDER BY c.created_at DESC LIMIT ?""", (posting_id, limit)).fetchall()
        return [dict(r) for r in rows]

    def comment_counts(self, posting_ids):
        if not posting_ids:
            return {}
        marks = ",".join("?" for _ in posting_ids)
        with self.db() as db:
            return {r[0]: r[1] for r in db.execute(f"""SELECT c.posting_id,count(*) FROM comments c JOIN users u ON u.id=c.user_id
                WHERE c.status='visible' AND u.banned=0 AND c.posting_id IN ({marks}) GROUP BY c.posting_id""", list(posting_ids))}

    def delete_comment(self, user_id, comment_id):
        with self.db() as db:
            return db.execute("DELETE FROM comments WHERE id=? AND user_id=?", (comment_id, user_id)).rowcount == 1

    def report_comment(self, user_id, comment_id, reason=""):
        """Denúncia única por usuário; ao atingir REPORTS_TO_HIDE denúncias distintas o comentário é ocultado."""
        with self.db() as db:
            row = db.execute("SELECT user_id FROM comments WHERE id=? AND status='visible'", (comment_id,)).fetchone()
            if row is None or row["user_id"] == user_id:
                return False
            db.execute("INSERT OR IGNORE INTO reports VALUES(?,?,?,?)", (comment_id, user_id, (reason or "")[:300], self.clock()))
            if db.execute("SELECT count(*) FROM reports WHERE comment_id=?", (comment_id,)).fetchone()[0] >= REPORTS_TO_HIDE:
                db.execute("UPDATE comments SET status='hidden' WHERE id=?", (comment_id,))
        return True

    # moderação (usada pela CLI de moderação, nunca exposta na web)
    def flagged(self):
        with self.db() as db:
            return [dict(r) for r in db.execute("""SELECT c.id,c.status,c.body,c.company,c.job_title,u.nickname,u.email,u.banned,
                (SELECT count(*) FROM reports r WHERE r.comment_id=c.id) AS reports
                FROM comments c JOIN users u ON u.id=c.user_id
                WHERE c.status='hidden' OR EXISTS(SELECT 1 FROM reports r WHERE r.comment_id=c.id) ORDER BY reports DESC,c.created_at DESC""")]

    def set_comment_status(self, comment_id, status):
        with self.db() as db:
            if status == "delete":
                return db.execute("DELETE FROM comments WHERE id=?", (comment_id,)).rowcount == 1
            if status == "visible":
                db.execute("DELETE FROM reports WHERE comment_id=?", (comment_id,))
            return db.execute("UPDATE comments SET status=? WHERE id=?", (status, comment_id)).rowcount == 1

    def set_banned(self, email, banned):
        with self.db() as db:
            return db.execute("UPDATE users SET banned=? WHERE email=?", (1 if banned else 0, (email or "").strip().lower())).rowcount == 1

    # ------------------------------------------------------------------ LGPD
    def export(self, user_id):
        with self.db() as db:
            user = db.execute("SELECT email,nickname,created_at,last_login FROM users WHERE id=?", (user_id,)).fetchone()
            visits = [dict(r) for r in db.execute("SELECT * FROM visits WHERE user_id=? ORDER BY last_view DESC", (user_id,))]
            comments = [dict(r) for r in db.execute("SELECT id,posting_id,job_title,company,body,created_at,status FROM comments WHERE user_id=? ORDER BY created_at DESC", (user_id,))]
        return {"conta": dict(user) if user else None, "historico": visits, "comentarios": comments,
                "perfil": get_profile(self, user_id)[0]}

    def delete_user(self, user_id, password):
        with self.db() as db:
            row = db.execute("SELECT pw_hash FROM users WHERE id=?", (user_id,)).fetchone()
        if not row or not verify_password(password[:MAX_PASSWORD], row["pw_hash"]):
            return False
        with self.db() as db:
            with db:
                db.execute("DELETE FROM users WHERE id=?", (user_id,))     # sessões e histórico saem por ON DELETE CASCADE
        return True
