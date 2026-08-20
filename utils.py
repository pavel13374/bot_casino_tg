# -*- coding: utf-8 -*-
"""Мелкие помощники: парсинг ставок, форматирование, блокировки, «занятость» игрока."""
from __future__ import annotations

import asyncio
import html
import random
from typing import Optional

from aiogram.types import User

import config
import database as db

money = config.money

# ── Блокировки и активные сессии ────────────────────────────────────────────
_locks: dict[int, asyncio.Lock] = {}
_busy: dict[int, str] = {}  # user_id -> название активной игры


def lock(user_id: int) -> asyncio.Lock:
    return _locks.setdefault(user_id, asyncio.Lock())


def busy_with(user_id: int) -> Optional[str]:
    return _busy.get(user_id)


def set_busy(user_id: int, game: str) -> None:
    _busy[user_id] = game


def clear_busy(user_id: int) -> None:
    _busy.pop(user_id, None)


# ── Имена ───────────────────────────────────────────────────────────────────
def esc(text: str | None) -> str:
    return html.escape(text or "")


def display_name(user: User) -> str:
    return esc(user.full_name or user.username or str(user.id))


def mention(user_id: int, name: str) -> str:
    return f'<a href="tg://user?id={user_id}">{esc(name)}</a>'


def row_name(row) -> str:
    """Имя из строки БД."""
    name = (row["first_name"] if "first_name" in row.keys() else None) or ""
    uname = (row["username"] if "username" in row.keys() else None) or ""
    if name:
        return esc(name[:32])
    if uname:
        return "@" + esc(uname)
    return f"id{row['user_id']}"


def row_mention(row) -> str:
    return mention(int(row["user_id"]), (row["first_name"] or row["username"] or f"id{row['user_id']}")[:32])


# ── Время ───────────────────────────────────────────────────────────────────
def human_time(seconds: int) -> str:
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    parts = []
    if h:
        parts.append(f"{h} ч")
    if m:
        parts.append(f"{m} мин")
    if s and not h:
        parts.append(f"{s} сек")
    return " ".join(parts) or "0 сек"


# ── Ставки ──────────────────────────────────────────────────────────────────
class BetError(Exception):
    pass


_MULT = {"k": 1_000, "к": 1_000, "m": 1_000_000, "м": 1_000_000,
         "kk": 1_000_000, "кк": 1_000_000, "b": 1_000_000_000, "б": 1_000_000_000}

_ALL_WORDS = {"все", "всё", "all", "va", "ва-банк", "вабанк", "allin", "all-in"}
_HALF_WORDS = {"половина", "пол", "half", "1/2"}


def parse_amount(text: str | None, balance: int, *, allow_all: bool = True) -> int:
    """'1k', '50%', 'все', '2.5кк', '1 000' -> int. Кидает BetError с текстом ошибки."""
    if not text:
        raise BetError("Не указана сумма.")
    t = text.strip().lower().replace(" ", "").replace("_", "").replace("'", "")
    if not t:
        raise BetError("Не указана сумма.")

    if allow_all and t in _ALL_WORDS:
        return int(balance)
    if allow_all and t in _HALF_WORDS:
        return int(balance) // 2

    if t.endswith("%"):
        try:
            pct = float(t[:-1].replace(",", "."))
        except ValueError:
            raise BetError("Не понял процент. Пример: <code>50%</code>")
        if not 0 < pct <= 100:
            raise BetError("Процент должен быть от 1 до 100.")
        return int(balance * pct / 100)

    mult = 1
    for suf in ("kk", "кк", "k", "к", "m", "м", "b", "б"):
        if t.endswith(suf) and len(t) > len(suf):
            mult = _MULT[suf]
            t = t[: -len(suf)]
            break

    t = t.replace(",", ".")
    try:
        value = float(t)
    except ValueError:
        raise BetError(
            "Не понял сумму. Можно так: <code>100</code>, <code>5k</code>, "
            "<code>2.5кк</code>, <code>50%</code>, <code>все</code>"
        )
    if value != value or value in (float("inf"), float("-inf")):
        raise BetError("Это не сумма.")
    return int(value * mult)


async def take_bet(user_id: int, raw: str | None, game: str,
                   *, min_bet: int | None = None, max_bet: int | None = None) -> int:
    """Проверяет и списывает ставку. Кидает BetError с готовым текстом для пользователя."""
    balance = await db.get_balance(user_id)
    amount = parse_amount(raw, balance)
    lo = config.MIN_BET if min_bet is None else min_bet
    hi = config.MAX_BET if max_bet is None else max_bet

    if amount < lo:
        raise BetError(f"Минимальная ставка — {money(lo)}")
    if hi > 0 and amount > hi:
        raise BetError(f"Максимальная ставка — {money(hi)}")
    if amount > config.HARD_CAP:
        raise BetError("😵 Столько СОКов не существует во вселенной. Помельче давай.")
    if amount > balance:
        raise BetError(
            f"Не хватает денег. На балансе {money(balance)}.\n"
            f"Попробуй /bomj — если совсем пусто, дадут {money(config.BEG_AMOUNT)}."
        )
    ok = await db.debit(user_id, amount, kind="bet", meta=game)
    if not ok:
        raise BetError("Не хватает денег на балансе.")
    return amount


def bar(value: float, total: float, width: int = 10, fill: str = "█", empty: str = "░") -> str:
    if total <= 0:
        return empty * width
    n = max(0, min(width, round(width * value / total)))
    return fill * n + empty * (width - n)


def weighted_choice(items: list, weights: list[float]):
    return random.choices(items, weights=weights, k=1)[0]
