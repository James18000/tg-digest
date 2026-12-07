"""
Storage for TG Digest.

- Uses Postgres when DATABASE_URL is set (e.g. a free Neon database), otherwise a local SQLite file.
- Each user is one row holding a JSON document (settings, progress, recent digests).
- Telegram login sessions are encrypted with a key derived from SECRET_KEY before they are stored.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import time
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

BASE = Path(__file__).resolve().parent
SESSION_DAYS = 30

SCHEMA = [
    "CREATE TABLE IF NOT EXISTS users (id BIGINT PRIMARY KEY, data TEXT NOT NULL, updated_at DOUBLE PRECISION NOT NULL)",
    "CREATE TABLE IF NOT EXISTS web_sessions (token TEXT PRIMARY KEY, user_id BIGINT NOT NULL, created_at DOUBLE PRECISION NOT NULL)",
]


def _secret_key() -> str:
    key = os.getenv("SECRET_KEY")
    if key:
        return key
    # Local development only: keep a generated key in a git-ignored file.
    path = BASE / ".secret_key"
    if not path.exists():
        path.write_text(secrets.token_urlsafe(48), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()


class Crypto:
    def __init__(self) -> None:
        digest = hashlib.sha256(_secret_key().encode()).digest()
        self.f = Fernet(base64.urlsafe_b64encode(digest))

    def encrypt(self, text: str) -> str:
        return self.f.encrypt(text.encode()).decode()

    def decrypt(self, token: str) -> str | None:
        try:
            return self.f.decrypt(token.encode()).decode()
        except InvalidToken:
            return None


class Store:
    def __init__(self) -> None:
        self.url = os.getenv("DATABASE_URL")
        self.pool = None   # asyncpg pool
        self.db = None     # aiosqlite connection

    @property
    def kind(self) -> str:
        return "postgres" if self.url else "sqlite"

    async def open(self) -> None:
        if self.url:
            import asyncpg
            # asyncpg doesn't understand channel_binding (Neon adds it to its connection strings).
            url = re.sub(r"([?&])channel_binding=[^&]*&?", r"\1", self.url).rstrip("?&")
            # statement_cache_size=0 keeps it compatible with poolers such as Neon's PgBouncer endpoint.
            # min_size=0 + idle timeout let a free Neon database go to sleep when nobody is using it.
            self.pool = await asyncpg.create_pool(url, min_size=0, max_size=5, statement_cache_size=0,
                                                  max_inactive_connection_lifetime=60)
        else:
            import aiosqlite
            self.db = await aiosqlite.connect(os.getenv("SQLITE_PATH") or BASE / "data.db")
        for sql in SCHEMA:
            await self.execute(sql)

    async def close(self) -> None:
        if self.pool:
            await self.pool.close()
        if self.db:
            await self.db.close()

    # --- tiny query helpers: write SQL with ? placeholders, converted to $1.. for Postgres ---

    def _sql(self, sql: str) -> str:
        if not self.pool:
            return sql
        n = 0

        def repl(_):
            nonlocal n
            n += 1
            return f"${n}"
        return re.sub(r"\?", repl, sql)

    async def execute(self, sql: str, *args) -> None:
        if self.pool:
            await self.pool.execute(self._sql(sql), *args)
        else:
            await self.db.execute(sql, args)
            await self.db.commit()

    async def fetch(self, sql: str, *args) -> list[tuple]:
        if self.pool:
            rows = await self.pool.fetch(self._sql(sql), *args)
            return [tuple(r) for r in rows]
        async with self.db.execute(sql, args) as cur:
            return list(await cur.fetchall())

    async def fetchone(self, sql: str, *args):
        rows = await self.fetch(sql, *args)
        return rows[0] if rows else None

    # --- users ---

    async def get_user(self, user_id: int) -> dict | None:
        row = await self.fetchone("SELECT data FROM users WHERE id = ?", int(user_id))
        return json.loads(row[0]) if row else None

    async def save_user(self, user: dict) -> None:
        await self.execute(
            "INSERT INTO users (id, data, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT (id) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at",
            int(user["id"]), json.dumps(user, ensure_ascii=False), time.time(),
        )

    async def delete_user(self, user_id: int) -> None:
        await self.execute("DELETE FROM web_sessions WHERE user_id = ?", int(user_id))
        await self.execute("DELETE FROM users WHERE id = ?", int(user_id))

    async def user_ids(self) -> list[int]:
        return [r[0] for r in await self.fetch("SELECT id FROM users")]

    async def count_users(self) -> int:
        row = await self.fetchone("SELECT COUNT(*) FROM users")
        return int(row[0]) if row else 0

    # --- browser sessions ---

    async def create_session(self, user_id: int) -> str:
        token = secrets.token_urlsafe(32)
        await self.execute("INSERT INTO web_sessions (token, user_id, created_at) VALUES (?, ?, ?)",
                           token, int(user_id), time.time())
        return token

    async def session_user(self, token: str | None) -> int | None:
        if not token:
            return None
        row = await self.fetchone("SELECT user_id, created_at FROM web_sessions WHERE token = ?", token)
        if not row:
            return None
        if time.time() - row[1] > SESSION_DAYS * 86400:
            await self.delete_session(token)
            return None
        return int(row[0])

    async def delete_session(self, token: str) -> None:
        await self.execute("DELETE FROM web_sessions WHERE token = ?", token)

    async def delete_expired_sessions(self) -> None:
        await self.execute("DELETE FROM web_sessions WHERE created_at < ?", time.time() - SESSION_DAYS * 86400)
