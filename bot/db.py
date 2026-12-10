"""SQLite storage: users and settings, daily limits (atomic), dialog history, Premium orders."""
from __future__ import annotations

import asyncio
import json
import secrets
import time
from datetime import date

import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id        INTEGER PRIMARY KEY,
    username       TEXT,
    first_name     TEXT,
    created_at     INTEGER NOT NULL,
    mode           TEXT NOT NULL DEFAULT 'assistant',
    web_search     INTEGER NOT NULL DEFAULT 0,
    deep           INTEGER NOT NULL DEFAULT 0,
    premium_until  INTEGER NOT NULL DEFAULT 0,
    dialog         INTEGER NOT NULL DEFAULT 1,
    model          TEXT
);
CREATE TABLE IF NOT EXISTS usage (
    user_id  INTEGER NOT NULL,
    day      TEXT NOT NULL,
    n        INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, day)
);
CREATE TABLE IF NOT EXISTS messages (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    dialog      INTEGER NOT NULL,
    role        TEXT NOT NULL,           -- user | assistant
    content     TEXT NOT NULL,           -- JSON (string or list of text blocks)
    created_at  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS messages_dialog ON messages(user_id, dialog, id);
CREATE TABLE IF NOT EXISTS orders (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    plan_id     TEXT NOT NULL,
    days        INTEGER NOT NULL,
    stars       INTEGER NOT NULL,
    token       TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'pending',
    charge_id   TEXT,
    created_at  INTEGER NOT NULL,
    paid_at     INTEGER
);
"""
MODES = ("assistant", "coder", "translator", "editor", "teacher")


def now() -> int:
    return int(time.time())


def today() -> str:
    return date.today().isoformat()


class Database:
    def __init__(self, path: str) -> None:
        self.path = path
        self.conn: aiosqlite.Connection | None = None
        self.lock = asyncio.Lock()

    async def connect(self) -> None:
        self.conn = await aiosqlite.connect(self.path, isolation_level=None)
        self.conn.row_factory = aiosqlite.Row
        await self.conn.execute("PRAGMA journal_mode=WAL")
        await self.conn.executescript(SCHEMA)
        cols = {r[1] for r in await (await self.conn.execute("PRAGMA table_info(users)")).fetchall()}
        if "model" not in cols:
            await self.conn.execute("ALTER TABLE users ADD COLUMN model TEXT")

    async def close(self) -> None:
        if self.conn:
            await self.conn.close()
            self.conn = None

    async def _exec(self, sql: str, args: tuple = ()):
        async with self.lock:
            return await self.conn.execute(sql, args)

    async def _all(self, sql: str, args: tuple = ()):
        async with self.lock:
            return list(await (await self.conn.execute(sql, args)).fetchall())

    async def _one(self, sql: str, args: tuple = ()):
        async with self.lock:
            return await (await self.conn.execute(sql, args)).fetchone()

    # ---- users ----------------------------------------------------------------------------
    async def upsert_user(self, user_id: int, username: str | None, first_name: str | None):
        await self._exec("INSERT INTO users (user_id, username, first_name, created_at) VALUES (?, ?, ?, ?) "
                         "ON CONFLICT(user_id) DO UPDATE SET username = excluded.username, first_name = excluded.first_name",
                         (user_id, username, first_name, now()))
        return await self.get_user(user_id)

    async def get_user(self, user_id: int):
        return await self._one("SELECT * FROM users WHERE user_id = ?", (user_id,))

    async def set_mode(self, user_id: int, mode: str) -> None:
        if mode not in MODES:
            raise ValueError(mode)
        await self._exec("UPDATE users SET mode = ? WHERE user_id = ?", (mode, user_id))

    async def set_model(self, user_id: int, model: str) -> None:
        await self._exec("UPDATE users SET model = ? WHERE user_id = ?", (model, user_id))

    async def toggle(self, user_id: int, field: str) -> None:
        assert field in ("web_search", "deep")
        await self._exec(f"UPDATE users SET {field} = 1 - {field} WHERE user_id = ?", (user_id,))

    @staticmethod
    def is_premium(user) -> bool:
        return user["premium_until"] > now()

    # ---- limits: one atomic statement, can't be raced past the limit ---------------------------
    async def take_request(self, user_id: int, limit: int) -> bool:
        day = today()
        async with self.lock:
            await self.conn.execute("INSERT OR IGNORE INTO usage (user_id, day, n) VALUES (?, ?, 0)", (user_id, day))
            cur = await self.conn.execute("UPDATE usage SET n = n + 1 WHERE user_id = ? AND day = ? AND n < ?",
                                          (user_id, day, limit))
            return bool(cur.rowcount)

    async def give_back(self, user_id: int) -> None:
        """Failed request (API error): don't charge it."""
        await self._exec("UPDATE usage SET n = MAX(0, n - 1) WHERE user_id = ? AND day = ?", (user_id, today()))

    async def used_today(self, user_id: int) -> int:
        row = await self._one("SELECT n FROM usage WHERE user_id = ? AND day = ?", (user_id, today()))
        return row["n"] if row else 0

    # ---- history ---------------------------------------------------------------------------------
    async def history(self, user_id: int, limit: int) -> list[dict]:
        user = await self.get_user(user_id)
        rows = await self._all("SELECT role, content FROM messages WHERE user_id = ? AND dialog = ? "
                               "ORDER BY id DESC LIMIT ?", (user_id, user["dialog"], limit))
        msgs = [{"role": r["role"], "content": json.loads(r["content"])} for r in reversed(rows)]
        while msgs and msgs[0]["role"] != "user":          # the API wants the first message from the user
            msgs.pop(0)
        return msgs

    async def add_turn(self, user_id: int, user_content, assistant_text: str) -> None:
        """Both halves of a turn at once, so history never ends up with two user messages in a row."""
        user = await self.get_user(user_id)
        async with self.lock:
            await self.conn.execute("BEGIN IMMEDIATE")
            try:
                for role, content in (("user", user_content), ("assistant", assistant_text)):
                    await self.conn.execute("INSERT INTO messages (user_id, dialog, role, content, created_at) "
                                            "VALUES (?, ?, ?, ?, ?)",
                                            (user_id, user["dialog"], role, json.dumps(content, ensure_ascii=False), now()))
                await self.conn.execute("COMMIT")
            except BaseException:
                await self.conn.execute("ROLLBACK")
                raise

    async def new_dialog(self, user_id: int) -> None:
        await self._exec("UPDATE users SET dialog = dialog + 1 WHERE user_id = ?", (user_id,))

    async def dialog_len(self, user_id: int) -> int:
        user = await self.get_user(user_id)
        row = await self._one("SELECT COUNT(*) AS n FROM messages WHERE user_id = ? AND dialog = ?",
                              (user_id, user["dialog"]))
        return row["n"] // 2

    # ---- orders --------------------------------------------------------------------------------------
    async def create_order(self, user_id: int, plan: dict) -> dict:
        cur = await self._exec("INSERT INTO orders (user_id, plan_id, days, stars, token, created_at) VALUES (?,?,?,?,?,?)",
                               (user_id, plan["id"], plan["days"], plan["stars"], secrets.token_hex(8), now()))
        return dict(await self.get_order(cur.lastrowid))

    async def get_order(self, oid: int):
        return await self._one("SELECT * FROM orders WHERE id = ?", (oid,))

    async def pay_and_apply(self, oid: int, charge_id: str) -> bool:
        async with self.lock:
            await self.conn.execute("BEGIN IMMEDIATE")
            try:
                o = await (await self.conn.execute("SELECT * FROM orders WHERE id = ?", (oid,))).fetchone()
                cur = await self.conn.execute("UPDATE orders SET status = 'paid', charge_id = ?, paid_at = ? "
                                              "WHERE id = ? AND status = 'pending'", (charge_id, now(), oid))
                if not o or not cur.rowcount:
                    await self.conn.execute("ROLLBACK")
                    return False
                await self.conn.execute("UPDATE users SET premium_until = MAX(premium_until, ?) + ? WHERE user_id = ?",
                                        (now(), o["days"] * 86400, o["user_id"]))
                await self.conn.execute("COMMIT")
                return True
            except BaseException:
                await self.conn.execute("ROLLBACK")
                raise

    async def stats(self) -> dict:
        row = await self._one(
            "SELECT (SELECT COUNT(*) FROM users) AS users,"
            " (SELECT COUNT(*) FROM users WHERE premium_until > ?) AS premium,"
            " (SELECT COALESCE(SUM(n), 0) FROM usage WHERE day = ?) AS today,"
            " (SELECT COALESCE(SUM(stars), 0) FROM orders WHERE status = 'paid' AND paid_at > ?) AS stars30",
            (now(), today(), now() - 30 * 86400))
        return dict(row)
