"""Cache de respostas e controle de orçamento diário de chamadas ao LLM (SQLite). Somente stdlib."""
import sqlite3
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
CREATE TABLE IF NOT EXISTS llm_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def _day(now):
    return datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%d")


class LlmLedger:
    """Grava uso por provedor/dia e respostas por chave de conteúdo (mesma página = nenhuma nova chamada)."""

    def __init__(self, db, clock=time.time):
        self.db, self.clock = db, clock
        db.executescript(SCHEMA_LLM)

    def set_budget(self, daily_calls):
        """Registra o teto diário vigente para que o painel (somente leitura) consiga mostrar o quanto resta."""
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO llm_meta(key,value) VALUES('daily_calls',?)", (str(int(daily_calls)),))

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


def _scalar(db, sql, params=(), default=None):
    try:
        row = db.execute(sql, params).fetchone()
    except sqlite3.OperationalError:               # tabela ainda não criada (a IA nunca rodou)
        return default
    return default if row is None or row[0] is None else row[0]


def usage_report(db, budget=None, now=None, days=7):
    """Uso da IA em números exatos (somente leitura): hoje, restante do teto, por provedor e por dia (datas em UTC)."""
    now = time.time() if now is None else now
    today = _day(now)
    if budget is None:
        stored = _scalar(db, "SELECT value FROM llm_meta WHERE key='daily_calls'")
        budget = int(stored) if stored is not None else None
    try:
        rows = db.execute("SELECT day,provider,calls,errors,prompt_tokens,completion_tokens FROM llm_usage WHERE day>=? ORDER BY day DESC,provider",
                          (_day(now - (days - 1) * 86400),)).fetchall()
    except sqlite3.OperationalError:
        rows = []
    keys = ("calls", "errors", "tokens_in", "tokens_out")
    by_day, by_provider = {}, []
    for day, provider, *values in rows:
        total = by_day.setdefault(day, dict.fromkeys(keys, 0))
        for k, v in zip(keys, values):
            total[k] += int(v)
        if day == today:
            by_provider.append({"provider": provider, **dict(zip(keys, map(int, values)))})
    now_totals = by_day.get(today, dict.fromkeys(keys, 0))
    calls = now_totals["calls"]
    return {"day": today, "budget": budget, "calls": calls, "errors": now_totals["errors"],
            "tokens_in": now_totals["tokens_in"], "tokens_out": now_totals["tokens_out"],
            "remaining": None if budget is None else max(0, budget - calls),
            "percent": None if not budget else round(100 * calls / budget, 1),
            "by_provider": by_provider, "days": [{"day": d, **v} for d, v in sorted(by_day.items(), reverse=True)],
            "cache_entries": int(_scalar(db, "SELECT count(*) FROM llm_cache", default=0))}
