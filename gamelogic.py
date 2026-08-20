# -*- coding: utf-8 -*-
"""Чистая логика игр без Telegram — легко тестируется и симулируется."""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

import config

# ════════════════════════════════════ СЛОТЫ ═════════════════════════════════
SLOT_SYMBOLS = ["🍒", "🍋", "🍊", "🔔", "⭐", "💎", "7️⃣"]
SLOT_WEIGHTS = [30, 25, 18, 13, 8, 5, 1]
TRIPLE_PAY = {"🍒": 5, "🍋": 8, "🍊": 12, "🔔": 25, "⭐": 60, "💎": 150, "7️⃣": 1000}
PAIR_PAY = {"💎": 3.0, "7️⃣": 5.0}
PAIR_DEFAULT = 1.05


def slots_spin(bet: int) -> tuple[list[str], int, str]:
    """→ (барабаны, выплата, текст результата). Выплата — полный возврат (со ставкой)."""
    reels = random.choices(SLOT_SYMBOLS, weights=SLOT_WEIGHTS, k=3)
    a, b, c = reels
    if a == b == c:
        mult = TRIPLE_PAY[a]
        if a == "7️⃣":
            label = f"🎇 ДЖЕКПОТ! ТРИ СЕМЁРКИ! x{mult}"
        else:
            label = f"🔥 Три {a} подряд! x{mult}"
        return reels, int(bet * mult), label
    pair = None
    for s in (a, b, c):
        if [a, b, c].count(s) == 2:
            pair = s
            break
    if pair:
        mult = PAIR_PAY.get(pair, PAIR_DEFAULT)
        return reels, int(bet * mult), f"✌️ Пара {pair} — x{mult}"
    return reels, 0, "💨 Мимо"


# ═══════════════════════════════════ РУЛЕТКА ════════════════════════════════
RED = {1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36}
BLACK = {2, 4, 6, 8, 10, 11, 13, 15, 17, 20, 22, 24, 26, 28, 29, 31, 33, 35}

ROULETTE_ALIASES = {
    "красное": "red", "red": "red", "кр": "red", "к": "red", "r": "red", "🔴": "red",
    "черное": "black", "чёрное": "black", "black": "black", "ч": "black", "b": "black", "⚫": "black",
    "зеленое": "green", "зелёное": "green", "green": "green", "зеро": "green", "zero": "green", "🟢": "green",
    "чет": "even", "чёт": "even", "четное": "even", "чётное": "even", "even": "even",
    "нечет": "odd", "нечёт": "odd", "нечетное": "odd", "нечётное": "odd", "odd": "odd",
    "мало": "low", "малые": "low", "low": "low", "1-18": "low",
    "много": "high", "большие": "high", "high": "high", "19-36": "high",
    "д1": "dozen1", "dozen1": "dozen1", "1д": "dozen1", "1-12": "dozen1",
    "д2": "dozen2", "dozen2": "dozen2", "2д": "dozen2", "13-24": "dozen2",
    "д3": "dozen3", "dozen3": "dozen3", "3д": "dozen3", "25-36": "dozen3",
}

BET_LABELS = {
    "red": "🔴 красное", "black": "⚫ чёрное", "green": "🟢 зеро",
    "even": "чётное", "odd": "нечётное", "low": "малые (1-18)", "high": "большие (19-36)",
    "dozen1": "1-я дюжина", "dozen2": "2-я дюжина", "dozen3": "3-я дюжина",
}


def parse_roulette_bet(raw: str) -> tuple[str, int | None] | None:
    raw = (raw or "").strip().lower()
    if not raw:
        return None
    if raw in ROULETTE_ALIASES:
        return ROULETTE_ALIASES[raw], None
    if raw.isdigit() and 0 <= int(raw) <= 36:
        return "number", int(raw)
    return None


def roulette_color(n: int) -> str:
    if n == 0:
        return "green"
    return "red" if n in RED else "black"


def roulette_emoji(n: int) -> str:
    return {"red": "🔴", "black": "⚫", "green": "🟢"}[roulette_color(n)]


def roulette_payout(kind: str, number: int | None, rolled: int, bet: int) -> tuple[int, float]:
    """→ (выплата, множитель). Выплата включает ставку."""
    color = roulette_color(rolled)
    win, mult = False, 0.0
    if kind == "number":
        win, mult = rolled == number, 36.0
    elif kind in ("red", "black", "green"):
        win, mult = color == kind, (36.0 if kind == "green" else 2.0)
    elif kind == "even":
        win, mult = rolled != 0 and rolled % 2 == 0, 2.0
    elif kind == "odd":
        win, mult = rolled % 2 == 1, 2.0
    elif kind == "low":
        win, mult = 1 <= rolled <= 18, 2.0
    elif kind == "high":
        win, mult = 19 <= rolled <= 36, 2.0
    elif kind == "dozen1":
        win, mult = 1 <= rolled <= 12, 3.0
    elif kind == "dozen2":
        win, mult = 13 <= rolled <= 24, 3.0
    elif kind == "dozen3":
        win, mult = 25 <= rolled <= 36, 3.0
    return (int(bet * mult) if win else 0), mult


# ════════════════════════════════════ КРАШ ══════════════════════════════════
def crash_point() -> float:
    """Момент краша. Матожидание с учётом преимущества казино ~3%."""
    u = random.random()
    if u < 0.001:                      # мгновенный краш
        return 1.00
    value = config.CRASH_HOUSE_EDGE / (1.0 - u)
    return max(1.00, math.floor(value * 100) / 100)


CRASH_STEPS = [1.10, 1.20, 1.32, 1.45, 1.60, 1.78, 1.98, 2.20, 2.45, 2.75,
               3.10, 3.50, 4.00, 4.60, 5.30, 6.20, 7.30, 8.60, 10.20, 12.50,
               15.00, 19.00, 24.00, 32.00, 45.00, 70.00, 120.00]


# ════════════════════════════════════ МИНЫ ══════════════════════════════════
MINES_CELLS = 25


def mines_multiplier(mines: int, opened: int) -> float:
    """Множитель после `opened` безопасных открытий."""
    if opened <= 0:
        return 1.0
    m = config.MINES_HOUSE_EDGE
    for i in range(opened):
        m *= (MINES_CELLS - i) / (MINES_CELLS - mines - i)
    return round(m, 2)


# ══════════════════════════════════ КОСТИ ═══════════════════════════════════
def dice_outcome(player: int, dealer: int, bet: int) -> tuple[int, str]:
    if player > dealer:
        return bet * 2, "win"
    if player == dealer:
        return int(bet * 0.8), "push"
    return 0, "lose"


# ═══════════════════════════════ БИТВА СТАВОК ═══════════════════════════════
def battle_winner(entries: list[tuple[int, int]]) -> int:
    """entries = [(user_id, ставка)]. Шанс победы пропорционален ставке."""
    ids = [e[0] for e in entries]
    weights = [max(1, e[1]) for e in entries]
    return random.choices(ids, weights=weights, k=1)[0]


# ═════════════════════════════════ РАНГИ ════════════════════════════════════
RANKS = [
    (0, "🪶 Бомж"),
    (1_000, "🧃 Новичок"),
    (5_000, "🎲 Игрок"),
    (25_000, "😎 Каталa"),
    (100_000, "💼 Делец"),
    (500_000, "🏦 Магнат"),
    (2_000_000, "👑 Легенда СОКа"),
    (10_000_000, "🛸 Соковыжималка"),
]


def rank_for(balance: int) -> str:
    title = RANKS[0][1]
    for threshold, name in RANKS:
        if balance >= threshold:
            title = name
    return title
