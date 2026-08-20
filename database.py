# -*- coding: utf-8 -*-
"""Слой работы с SQLite. Одно соединение + WAL, все операции с балансом атомарны."""
from __future__ import annotations

import time
from typing import Any, Iterable, Optional

import aiosqlite

import config

_db: Optional[aiosqlite.Connection] = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id       INTEGER PRIMARY KEY,
    username      TEXT,
    first_name    TEXT,
    balance       INTEGER NOT NULL DEFAULT 0,
    total_wagered INTEGER NOT NULL DEFAULT 0,
    total_won     INTEGER NOT NULL DEFAULT 0,
    total_lost    INTEGER NOT NULL DEFAULT 0,
    games_played  INTEGER NOT NULL DEFAULT 0,
    games_won     INTEGER NOT NULL DEFAULT 0,
    biggest_win   INTEGER NOT NULL DEFAULT 0,
    biggest_loss  INTEGER NOT NULL DEFAULT 0,
    beg_count     INTEGER NOT NULL DEFAULT 0,
    beg_total     INTEGER NOT NULL DEFAULT 0,
    gifted_in     INTEGER NOT NULL DEFAULT 0,
    bonus_streak  INTEGER NOT NULL DEFAULT 0,
    is_admin      INTEGER NOT NULL DEFAULT 0,
    is_banned     INTEGER NOT NULL DEFAULT 0,
    created_at    INTEGER NOT NULL,
    last_seen     INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS transactions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL,
    kind          TEXT NOT NULL,
    amount        INTEGER NOT NULL,
    balance_after INTEGER NOT NULL,
    meta          TEXT,
    created_at    INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tx_user ON transactions(user_id, created_at);

CREATE TABLE IF NOT EXISTS game_history (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL,
    chat_id    INTEGER,
    game       TEXT NOT NULL,
    bet        INTEGER NOT NULL,
    payout     INTEGER NOT NULL,
    profit     INTEGER NOT NULL,
    result     TEXT,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_gh_user ON game_history(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_gh_game ON game_history(game);

CREATE TABLE IF NOT EXISTS cooldowns (
    user_id INTEGER NOT NULL,
    key     TEXT NOT NULL,
    ready_at INTEGER NOT NULL,
    PRIMARY KEY (user_id, key)
);

CREATE TABLE IF NOT EXISTS kv (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""


async def init() -> None:
    global _db
    _db = await aiosqlite.connect(config.DB_PATH)
    _db.row_factory = aiosqlite.Row
    await _db.execute("PRAGMA journal_mode=WAL")
    await _db.execute("PRAGMA foreign_keys=ON")
    await _db.execute("PRAGMA busy_timeout=5000")
    await _db.executescript(SCHEMA)
    await _db.commit()


async def close() -> None:
    if _db is not None:
        await _db.close()


def db() -> aiosqlite.Connection:
    if _db is None:
        raise RuntimeError("База не инициализирована — вызови database.init()")
    return _db


async def _fetchone(sql: str, params: Iterable[Any] = ()) -> Optional[aiosqlite.Row]:
    async with db().execute(sql, tuple(params)) as cur:
        return await cur.fetchone()


async def _fetchall(sql: str, params: Iterable[Any] = ()) -> list[aiosqlite.Row]:
    async with db().execute(sql, tuple(params)) as cur:
        return list(await cur.fetchall())


# ── Пользователи ────────────────────────────────────────────────────────────
async def ensure_user(user_id: int, username: str | None, first_name: str | None) -> aiosqlite.Row:
    now = int(time.time())
    await db().execute(
        """INSERT INTO users (user_id, username, first_name, balance, created_at, last_seen, is_admin)
           VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(user_id) DO UPDATE SET
             username = COALESCE(excluded.username, users.username),
             first_name = COALESCE(excluded.first_name, users.first_name),
             last_seen = excluded.last_seen""",
        (user_id, username, first_name, config.START_BALANCE, now, now,
         1 if user_id in config.ADMIN_IDS else 0),
    )
    await db().commit()
    row = await _fetchone("SELECT * FROM users WHERE user_id = ?", (user_id,))
    assert row is not None
    return row


async def get_user(user_id: int) -> Optional[aiosqlite.Row]:
    return await _fetchone("SELECT * FROM users WHERE user_id = ?", (user_id,))


async def find_user_by_username(username: str) -> Optional[aiosqlite.Row]:
    return await _fetchone(
        "SELECT * FROM users WHERE lower(username) = lower(?)", (username.lstrip("@"),)
    )


async def get_balance(user_id: int) -> int:
    row = await _fetchone("SELECT balance FROM users WHERE user_id = ?", (user_id,))
    return int(row["balance"]) if row else 0


async def count_users() -> int:
    row = await _fetchone("SELECT COUNT(*) AS c FROM users")
    return int(row["c"]) if row else 0


async def all_user_ids() -> list[int]:
    rows = await _fetchall("SELECT user_id FROM users WHERE is_banned = 0")
    return [int(r["user_id"]) for r in rows]


# ── Деньги ──────────────────────────────────────────────────────────────────
async def log_tx(user_id: int, kind: str, amount: int, balance_after: int, meta: str = "") -> None:
    await db().execute(
        "INSERT INTO transactions (user_id, kind, amount, balance_after, meta, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, kind, int(amount), int(balance_after), meta, int(time.time())),
    )


async def debit(user_id: int, amount: int, kind: str = "bet", meta: str = "") -> bool:
    """Атомарно списывает amount. Возвращает False, если денег не хватило."""
    amount = int(amount)
    if amount <= 0:
        return False
    cur = await db().execute(
        "UPDATE users SET balance = balance - ? WHERE user_id = ? AND balance >= ?",
        (amount, user_id, amount),
    )
    if cur.rowcount == 0:
        await db().commit()
        return False
    bal = await get_balance(user_id)
    await log_tx(user_id, kind, -amount, bal, meta)
    await db().commit()
    return True


async def credit(user_id: int, amount: int, kind: str = "win", meta: str = "") -> int:
    amount = int(amount)
    if amount != 0:
        await db().execute(
            "UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, user_id)
        )
    bal = await get_balance(user_id)
    if amount != 0:
        await log_tx(user_id, kind, amount, bal, meta)
    await db().commit()
    return bal


async def set_balance(user_id: int, amount: int, meta: str = "admin_set") -> int:
    await db().execute("UPDATE users SET balance = ? WHERE user_id = ?", (int(amount), user_id))
    await log_tx(user_id, "admin_set", int(amount), int(amount), meta)
    await db().commit()
    return int(amount)


async def add_gifted(user_id: int, amount: int) -> None:
    await db().execute(
        "UPDATE users SET gifted_in = gifted_in + ? WHERE user_id = ?", (int(amount), user_id)
    )
    await db().commit()


# ── Статистика игр ──────────────────────────────────────────────────────────
async def record_game(user_id: int, game: str, bet: int, payout: int,
                      result: str = "", chat_id: int | None = None) -> None:
    """bet — сколько поставлено (уже списано), payout — сколько вернулось на баланс."""
    bet, payout = int(bet), int(payout)
    profit = payout - bet
    now = int(time.time())
    await db().execute(
        "INSERT INTO game_history (user_id, chat_id, game, bet, payout, profit, result, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (user_id, chat_id, game, bet, payout, profit, result, now),
    )
    await db().execute(
        """UPDATE users SET
             games_played  = games_played + 1,
             games_won     = games_won + ?,
             total_wagered = total_wagered + ?,
             total_won     = total_won + ?,
             total_lost    = total_lost + ?,
             biggest_win   = MAX(biggest_win, ?),
             biggest_loss  = MAX(biggest_loss, ?)
           WHERE user_id = ?""",
        (1 if profit > 0 else 0, bet, max(profit, 0), max(-profit, 0),
         max(profit, 0), max(-profit, 0), user_id),
    )
    await db().commit()


async def user_game_breakdown(user_id: int) -> list[aiosqlite.Row]:
    return await _fetchall(
        """SELECT game,
                  COUNT(*)                                AS played,
                  SUM(bet)                                AS wagered,
                  SUM(profit)                             AS profit,
                  SUM(CASE WHEN profit > 0 THEN 1 ELSE 0 END) AS wins
           FROM game_history WHERE user_id = ?
           GROUP BY game ORDER BY played DESC""",
        (user_id,),
    )


async def last_games(user_id: int, limit: int = 10) -> list[aiosqlite.Row]:
    return await _fetchall(
        "SELECT * FROM game_history WHERE user_id = ? ORDER BY id DESC LIMIT ?",
        (user_id, limit),
    )


# ── Топы ────────────────────────────────────────────────────────────────────
TOP_QUERIES: dict[str, tuple[str, str, str]] = {
    # ключ: (заголовок, поле, SQL)
    "balance": ("💰 Топ по балансу", "balance",
                "SELECT user_id, username, first_name, balance AS val FROM users "
                "WHERE is_banned = 0 ORDER BY balance DESC LIMIT ?"),
    "profit": ("📈 Топ по чистому профиту", "profit",
               "SELECT user_id, username, first_name, (total_won - total_lost) AS val FROM users "
               "WHERE games_played > 0 ORDER BY val DESC LIMIT ?"),
    "loss": ("💀 Топ сливателей", "total_lost",
             "SELECT user_id, username, first_name, (total_lost - total_won) AS val FROM users "
             "WHERE games_played > 0 ORDER BY val DESC LIMIT ?"),
    "wagered": ("🎰 Топ по обороту ставок", "total_wagered",
                "SELECT user_id, username, first_name, total_wagered AS val FROM users "
                "WHERE games_played > 0 ORDER BY val DESC LIMIT ?"),
    "bigwin": ("🍀 Топ по самому жирному выигрышу", "biggest_win",
               "SELECT user_id, username, first_name, biggest_win AS val FROM users "
               "WHERE biggest_win > 0 ORDER BY val DESC LIMIT ?"),
    "bigloss": ("🔥 Топ по самому больному проигрышу", "biggest_loss",
                "SELECT user_id, username, first_name, biggest_loss AS val FROM users "
                "WHERE biggest_loss > 0 ORDER BY val DESC LIMIT ?"),
    "games": ("🎮 Топ по количеству игр", "games_played",
              "SELECT user_id, username, first_name, games_played AS val FROM users "
              "WHERE games_played > 0 ORDER BY val DESC LIMIT ?"),
    "beg": ("🥺 Топ попрошаек", "beg_count",
            "SELECT user_id, username, first_name, beg_count AS val FROM users "
            "WHERE beg_count > 0 ORDER BY val DESC LIMIT ?"),
}


async def get_top(key: str, limit: int = 10) -> list[aiosqlite.Row]:
    if key not in TOP_QUERIES:
        key = "balance"
    return await _fetchall(TOP_QUERIES[key][2], (limit,))


async def user_rank(user_id: int, key: str) -> int:
    field = TOP_QUERIES.get(key, TOP_QUERIES["balance"])[1]
    if key == "profit":
        expr = "(total_won - total_lost)"
    elif key == "loss":
        expr = "(total_lost - total_won)"
    else:
        expr = field
    row = await _fetchone(
        f"SELECT COUNT(*) + 1 AS r FROM users WHERE {expr} > "
        f"(SELECT {expr} FROM users WHERE user_id = ?)",
        (user_id,),
    )
    return int(row["r"]) if row else 0


async def global_stats() -> dict[str, Any]:
    u = await _fetchone(
        "SELECT COUNT(*) AS users, COALESCE(SUM(balance),0) AS money, "
        "COALESCE(SUM(total_wagered),0) AS wagered, COALESCE(SUM(games_played),0) AS games, "
        "COALESCE(SUM(beg_total),0) AS begged FROM users"
    )
    g = await _fetchone(
        "SELECT COALESCE(SUM(bet),0) AS bet, COALESCE(SUM(payout),0) AS payout FROM game_history"
    )
    top_game = await _fetchall(
        "SELECT game, COUNT(*) AS c FROM game_history GROUP BY game ORDER BY c DESC LIMIT 5"
    )
    return {
        "users": int(u["users"]), "money": int(u["money"]), "wagered": int(u["wagered"]),
        "games": int(u["games"]), "begged": int(u["begged"]),
        "bet": int(g["bet"]), "payout": int(g["payout"]),
        "top_games": [(r["game"], int(r["c"])) for r in top_game],
    }


# ── Кулдауны ────────────────────────────────────────────────────────────────
async def cooldown_left(user_id: int, key: str) -> int:
    row = await _fetchone(
        "SELECT ready_at FROM cooldowns WHERE user_id = ? AND key = ?", (user_id, key)
    )
    if not row:
        return 0
    return max(0, int(row["ready_at"]) - int(time.time()))


async def set_cooldown(user_id: int, key: str, seconds: int) -> None:
    await db().execute(
        "INSERT INTO cooldowns (user_id, key, ready_at) VALUES (?, ?, ?) "
        "ON CONFLICT(user_id, key) DO UPDATE SET ready_at = excluded.ready_at",
        (user_id, key, int(time.time()) + int(seconds)),
    )
    await db().commit()


# ── Прочее ──────────────────────────────────────────────────────────────────
async def bump_beg(user_id: int, amount: int) -> None:
    await db().execute(
        "UPDATE users SET beg_count = beg_count + 1, beg_total = beg_total + ? WHERE user_id = ?",
        (int(amount), user_id),
    )
    await db().commit()


async def set_bonus_streak(user_id: int, streak: int) -> None:
    await db().execute("UPDATE users SET bonus_streak = ? WHERE user_id = ?", (int(streak), user_id))
    await db().commit()


async def set_admin(user_id: int, flag: bool) -> None:
    await db().execute("UPDATE users SET is_admin = ? WHERE user_id = ?", (1 if flag else 0, user_id))
    await db().commit()


async def set_banned(user_id: int, flag: bool) -> None:
    await db().execute("UPDATE users SET is_banned = ? WHERE user_id = ?", (1 if flag else 0, user_id))
    await db().commit()


async def is_admin(user_id: int) -> bool:
    if user_id in config.ADMIN_IDS:
        return True
    row = await _fetchone("SELECT is_admin FROM users WHERE user_id = ?", (user_id,))
    return bool(row and row["is_admin"])


async def admin_count() -> int:
    row = await _fetchone("SELECT COUNT(*) AS c FROM users WHERE is_admin = 1")
    return int(row["c"]) if row else 0
