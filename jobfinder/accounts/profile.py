"""Perfil mestre e lista de donos (recursos restritos). Grava em users.sqlite3 pelo processo do site."""
import json
import time
from pathlib import Path

from jobfinder.domain.profile import ProfileError, empty_profile, normalize_profile

PROFILE_SCHEMA = """
CREATE TABLE IF NOT EXISTS profiles (
 user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
 data TEXT NOT NULL, updated_at REAL NOT NULL
);
"""
MAX_BYTES = 200_000


def load_owner_emails(path):
    """Arquivo {"emails": [...]}: quem pode usar recursos restritos (ex.: perfil mestre). Ausente = ninguém."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return frozenset(e.strip().lower() for e in data.get("emails", []) if isinstance(e, str) and "@" in e)
    except (OSError, ValueError, AttributeError):
        return frozenset()


def get_profile(accounts, user_id):
    """(perfil, updated_at). Sem perfil salvo devolve o modelo vazio e None."""
    with accounts.db() as db:
        row = db.execute("SELECT data,updated_at FROM profiles WHERE user_id=?", (user_id,)).fetchone()
    if row is None:
        return empty_profile(), None
    try:
        return normalize_profile(json.loads(row["data"])), row["updated_at"]
    except (ValueError, ProfileError):
        return empty_profile(), row["updated_at"]


def put_profile(accounts, user_id, raw):
    """Valida e grava; levanta ProfileError com mensagem segura para o usuário."""
    profile = normalize_profile(raw)
    data = json.dumps(profile, ensure_ascii=False, separators=(",", ":"))
    if len(data.encode()) > MAX_BYTES:
        raise ProfileError("perfil: muito grande")
    now = time.time()
    with accounts.db() as db:
        db.execute("INSERT INTO profiles(user_id,data,updated_at) VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET data=excluded.data,updated_at=excluded.updated_at",
                   (user_id, data, now))
    return profile, now
