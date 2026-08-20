# -*- coding: utf-8 -*-
"""Самопроверка логики без Telegram: python selftest.py"""
from __future__ import annotations

import asyncio
import os
import random
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config

config.DB_PATH = os.path.join(tempfile.gettempdir(), "casino_selftest.db")
if os.path.exists(config.DB_PATH):
    os.remove(config.DB_PATH)

import database as db  # noqa: E402
import gamelogic as gl  # noqa: E402
import utils as u  # noqa: E402

ok = fail = 0


def check(name: str, cond: bool, note: str = "") -> None:
    global ok, fail
    if cond:
        ok += 1
        print(f"  ✅ {name} {note}")
    else:
        fail += 1
        print(f"  ❌ {name} {note}")


async def main() -> None:
    print("\n=== ПАРСИНГ СТАВОК ===")
    check("100", u.parse_amount("100", 5000) == 100)
    check("5k", u.parse_amount("5k", 5000) == 5000)
    check("2.5кк", u.parse_amount("2.5кк", 0) == 2_500_000)
    check("50%", u.parse_amount("50%", 5000) == 2500)
    check("все", u.parse_amount("все", 777) == 777)
    check("половина", u.parse_amount("половина", 777) == 388)
    try:
        u.parse_amount("абырвалг", 100)
        check("мусор отклоняется", False)
    except u.BetError:
        check("мусор отклоняется", True)

    print("\n=== БАЗА ДАННЫХ ===")
    await db.init()
    await db.ensure_user(1, "vexasm", "Паша")
    await db.ensure_user(2, "friend", "Друг")
    check("стартовый баланс", await db.get_balance(1) == config.START_BALANCE)
    await db.ensure_user(1, "vexasm", "Паша")
    check("повторный вход не сбрасывает баланс", await db.get_balance(1) == config.START_BALANCE)

    check("списание работает", await db.debit(1, 500))
    check("баланс после списания", await db.get_balance(1) == config.START_BALANCE - 500)
    check("нельзя уйти в минус", not await db.debit(1, 10 ** 9))
    check("баланс не изменился", await db.get_balance(1) == config.START_BALANCE - 500)
    await db.credit(1, 500)
    check("зачисление", await db.get_balance(1) == config.START_BALANCE)

    # гонка: 20 одновременных списаний по 100 при балансе 1000
    await db.set_balance(2, 1000)
    results = await asyncio.gather(*[db.debit(2, 100) for _ in range(20)])
    check("нет двойного списания при гонке",
          sum(results) == 10 and await db.get_balance(2) == 0,
          f"(успешных {sum(results)}, баланс {await db.get_balance(2)})")

    await db.record_game(1, "slots", 100, 500, "три вишни")
    await db.record_game(1, "slots", 100, 0, "мимо")
    row = await db.get_user(1)
    check("статистика игр", row["games_played"] == 2 and row["games_won"] == 1)
    check("учёт выигрыша/проигрыша",
          row["total_won"] == 400 and row["total_lost"] == 100)
    check("самый жирный куш", row["biggest_win"] == 400)

    top = await db.get_top("balance", 5)
    check("топ по балансу строится", len(top) == 2 and top[0]["user_id"] == 1)
    for key in db.TOP_QUERIES:
        await db.get_top(key, 5)
        await db.user_rank(1, key)
    check("все топы и ранги отрабатывают", True)
    s = await db.global_stats()
    check("общая статистика", s["users"] == 2 and s["games"] == 2)
    br = await db.user_game_breakdown(1)
    check("разбивка по играм", len(br) == 1 and br[0]["played"] == 2)

    await db.set_cooldown(1, "beg", 60)
    check("кулдаун ставится", 55 <= await db.cooldown_left(1, "beg") <= 60)

    print("\n=== RTP ИГР (симуляция) ===")
    n, bet = 400_000, 100

    total = sum(gl.slots_spin(bet)[1] for _ in range(n))
    rtp = total / (n * bet)
    check("слоты RTP 92-99%", 0.92 <= rtp <= 0.99, f"→ {rtp * 100:.2f}%")

    for kind in ("red", "even", "dozen1", "number"):
        total = 0
        for _ in range(n // 2):
            rolled = random.randint(0, 36)
            total += gl.roulette_payout(kind, 7, rolled, bet)[0]
        rtp = total / (n / 2 * bet)
        check(f"рулетка «{kind}» RTP 92-102%", 0.92 <= rtp <= 1.02, f"→ {rtp * 100:.2f}%")

    total = sum(gl.dice_outcome(random.randint(1, 6), random.randint(1, 6), bet)[0]
                for _ in range(n // 2))
    rtp = total / (n / 2 * bet)
    check("кости RTP 94-99%", 0.94 <= rtp <= 0.99, f"→ {rtp * 100:.2f}%")

    for target in (1.5, 3.0, 10.0):
        wins = sum(1 for _ in range(n // 2) if gl.crash_point() >= target)
        rtp = wins * target / (n / 2)
        check(f"краш (авто x{target}) RTP 93-101%", 0.93 <= rtp <= 1.01, f"→ {rtp * 100:.2f}%")

    for mines in (1, 3, 5, 10):
        for picks in (1, 3, 5):
            p = 1.0
            for i in range(picks):
                p *= (25 - mines - i) / (25 - i)
            rtp = p * gl.mines_multiplier(mines, picks)
            check(f"мины {mines}💣 / {picks} клеток RTP ~97%", 0.95 <= rtp <= 0.99,
                  f"→ {rtp * 100:.2f}%")

    print("\n=== БИТВА СТАВОК (шансы пропорциональны) ===")
    entries = [(1, 1000), (2, 3000)]
    wins = {1: 0, 2: 0}
    for _ in range(60_000):
        wins[gl.battle_winner(entries)] += 1
    share = wins[2] / 60_000
    check("шанс = доля ставки (25% / 75%)", 0.73 <= share <= 0.77, f"→ {share * 100:.1f}% у второго")

    print("\n=== ПРОЧЕЕ ===")
    check("ранги растут", gl.rank_for(0) != gl.rank_for(10 ** 7))
    check("парсер рулетки: красное", gl.parse_roulette_bet("красное") == ("red", None))
    check("парсер рулетки: 17", gl.parse_roulette_bet("17") == ("number", 17))
    check("парсер рулетки: мусор", gl.parse_roulette_bet("хопа") is None)
    check("зеро зелёное", gl.roulette_color(0) == "green")
    check("время человеком", u.human_time(3661) == "1 ч 1 мин")

    await db.close()
    os.remove(config.DB_PATH)
    print(f"\n{'=' * 46}\nИТОГ: ✅ {ok} успешно, ❌ {fail} провалено\n{'=' * 46}")
    sys.exit(1 if fail else 0)


if __name__ == "__main__":
    asyncio.run(main())
