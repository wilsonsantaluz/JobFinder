"""Cache de respostas e controle de orçamento diário de chamadas ao LLM (SQLite). Somente stdlib."""
import time
from datetime import datetime, timezone

SCHEMA_LLM = """
CREATE TABLE IF NOT EXISTS llm_usage (
 day TEXT NOT NULL, provider TEXT NOT NULL, calls INTEGER NOT NULL DEFAULT 0, errors INTEGER NOT NULL DEFAULT 0,
 prompt_tokens INTEGER NOT NULL DEFAULT 0, completion_tokens INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(day, provider)
);
CREATE TABLE IF NOT EXISTS llm_cache (
 key TEXT PRIMARY KEY, response TEXT NOT NULL, provider TEXT NOT NULL, created_at REAL NOT NULL
);
"""


def _day(now):
    return datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%d")


class LlmLedger:
    """Grava uso por provedor/dia e respostas por chave de conteúdo (mesma página = nenhuma nova chamada)."""

    def __init__(self, db, clock=time.time):
        self.db, self.clock = db, clock
        db.executescript(SCHEMA_LLM)

    def calls_today(self):
        row = self.db.execute("SELECT COALESCE(SUM(calls),0) FROM llm_usage WHERE day=?", (_day(self.clock()),)).fetchone()
        return int(row[0])

    def record(self, provider, prompt_tokens=0, completion_tokens=0, error=False):
        with self.db:
            self.db.execute("""INSERT INTO llm_usage(day,provider,calls,errors,prompt_tokens,completion_tokens) VALUES(?,?,?,?,?,?)
                ON CONFLICT(day,provider) DO UPDATE SET calls=calls+excluded.calls, errors=errors+excluded.errors,
                prompt_tokens=prompt_tokens+excluded.prompt_tokens, completion_tokens=completion_tokens+excluded.completion_tokens""",
                (_day(self.clock()), provider, 0 if error else 1, 1 if error else 0, int(prompt_tokens or 0), int(completion_tokens or 0)))

    def cached(self, key, max_age=30 * 86400):
        row = self.db.execute("SELECT response FROM llm_cache WHERE key=? AND created_at>=?", (key, self.clock() - max_age)).fetchone()
        return row[0] if row else None

    def store(self, key, response, provider):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO llm_cache(key,response,provider,created_at) VALUES(?,?,?,?)", (key, response, provider, self.clock()))

    def summary(self, days=7):
        rows = self.db.execute("SELECT day,provider,calls,errors,prompt_tokens,completion_tokens FROM llm_usage ORDER BY day DESC,provider LIMIT ?", (days * 4,)).fetchall()
        return [dict(zip(("day", "provider", "calls", "errors", "prompt_tokens", "completion_tokens"), r)) for r in rows]
