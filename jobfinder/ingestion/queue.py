"""Fila persistente SQLite com leases recuperáveis, retry exponencial e Retry-After."""
import uuid
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError

from jobfinder.infra.http_client import canonical

QUEUE_SCHEMA = """
CREATE TABLE IF NOT EXISTS catalog_tasks (
 id INTEGER PRIMARY KEY, source TEXT NOT NULL, url TEXT NOT NULL,
 kind TEXT NOT NULL, label TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT 'pending',
 next_due REAL NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0,
 lease_until REAL, lease_token TEXT, last_checked REAL, last_error TEXT,
 UNIQUE(source,url,kind)
);
CREATE INDEX IF NOT EXISTS idx_catalog_due ON catalog_tasks(state,next_due);
CREATE TABLE IF NOT EXISTS catalog_events (
 id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES catalog_tasks(id),
 checked_at REAL NOT NULL, state TEXT NOT NULL, discovered INTEGER NOT NULL,
 reason TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS company_leads (
 source TEXT NOT NULL, profile_url TEXT NOT NULL, name TEXT NOT NULL,
 state TEXT NOT NULL, domain TEXT, observed_at REAL NOT NULL, reason TEXT NOT NULL,
 PRIMARY KEY(source,profile_url)
);
CREATE TABLE IF NOT EXISTS catalog_cycles (
 id INTEGER PRIMARY KEY, started_at REAL NOT NULL, finished_at REAL,
 tasks_processed INTEGER NOT NULL DEFAULT 0, new_companies INTEGER NOT NULL DEFAULT 0,
 visited INTEGER NOT NULL DEFAULT 0
);
"""


def enqueue(db, source, url, kind, label="", due=0):
    url = canonical(url)
    return db.execute("""INSERT OR IGNORE INTO catalog_tasks(source,url,kind,label,next_due)
                        VALUES(?,?,?,?,?)""", (source, url, kind, label, due)).rowcount


def claim(db, now, lease_seconds=900):
    """Atomic claim, including recovery after a worker dies."""
    token = uuid.uuid4().hex
    db.execute("BEGIN IMMEDIATE")
    try:
        row = db.execute("""SELECT id FROM catalog_tasks
          WHERE (state IN ('pending','retry') AND next_due<=?)
             OR (state='running' AND lease_until<=?)
          ORDER BY next_due,id LIMIT 1""", (now, now)).fetchone()
        if row is None:
            db.commit()
            return None
        db.execute("""UPDATE catalog_tasks SET state='running',lease_token=?,lease_until=?
                      WHERE id=?""", (token, now + lease_seconds, row["id"]))
        task = dict(db.execute("SELECT * FROM catalog_tasks WHERE id=?", (row["id"],)).fetchone())
        db.commit()
        return task
    except BaseException:
        db.rollback()
        raise


def retry_after(exc, now):
    if not isinstance(exc, HTTPError) or not exc.headers:
        return 0
    value = exc.headers.get("Retry-After")
    if not value:
        return 0
    try:
        return max(0, int(value))
    except ValueError:
        try:
            return max(0, parsedate_to_datetime(value).timestamp() - now)
        except (ValueError, TypeError, OverflowError):
            return 0


def finish(db, task, now, success, count, reason, refresh_seconds=86400, delay=0):
    """Lease-token check prevents stale workers from overwriting another worker."""
    if success:
        state, attempts, due = "pending", 0, now + refresh_seconds
    else:
        attempts = task["attempts"] + 1
        state = "retry"
        due = now + max(delay, min(7 * 86400, 300 * (2 ** min(attempts - 1, 10))))
    result = db.execute("""UPDATE catalog_tasks SET state=?,attempts=?,next_due=?,
      lease_until=NULL,lease_token=NULL,last_checked=?,last_error=?
      WHERE id=? AND lease_token=?""",
      (state, attempts, due, now, None if success else str(reason)[:2000], task["id"], task["lease_token"]))
    if result.rowcount != 1:
        raise RuntimeError("Lease expirado ou substituído; descartando resultado")
    db.execute("INSERT INTO catalog_events(task_id,checked_at,state,discovered,reason) VALUES(?,?,?,?,?)",
               (task["id"], now, "ok" if success else "retry", count, str(reason)[:2000]))
    return due
