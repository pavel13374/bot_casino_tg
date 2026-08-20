# -*- coding: utf-8 -*-
"""Старт, помощь, профиль, статистика, история."""
from __future__ import annotations

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.types import (CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup,
                           Message)

import config
import database as db
import gamelogic as gl
import keyboards as kb
import utils as u
from utils import money

router = Router(name="common")

WELCOME = f"""🧃 <b>SOC CASINO</b> — казино на {config.CUR}

Внутренняя валюта: <b>{config.CUR}</b> ({config.CUR_SHORT}) {config.CUR_EMOJI}
Новичкам сразу капает <b>{money(config.START_BALANCE)}</b>.
Слил всё? <code>/bomj</code> — соцпомощь {money(config.BEG_AMOUNT)}, чтоб было на что отыграться.

<b>Играть:</b>
🎰 <code>/slots 100</code> — слоты
🎡 <code>/roulette 100 красное</code> — рулетка
🎲 <code>/dice 100</code> — кости против бота
🚀 <code>/crash 100</code> — забери до взрыва
💣 <code>/mines 100 3</code> — сапёр на деньги

<b>PvP:</b>
🪙 <code>/duel 500</code> — дуэль на монетке 1 на 1
⚔️ <code>/battle 500</code> — битва ставок: чем больше поставил, тем выше шанс

<b>Ещё:</b>
👤 /profile · 📊 /stats · 🏆 /top · 🎁 /bonus · 💼 /work · 💸 <code>/pay @ник 500</code>

Полный список — /help"""

HELP = f"""📖 <b>Команды SOC Casino</b>

<b>💰 Деньги</b>
/balance (/bal, /b) — баланс
/bomj (/beg) — попросить {money(config.BEG_AMOUNT)}, если на балансе меньше {money(config.BEG_THRESHOLD)}
/bonus — ежедневный бонус (растёт за серию дней)
/work — подработка раз в {u.human_time(config.WORK_COOLDOWN)}
/pay @ник 500 — перевести деньги (можно ответом на сообщение)

<b>🎮 Игры на одного</b>
/slots &lt;ставка&gt; — слоты. 3 одинаковых до x1000
/roulette &lt;ставка&gt; &lt;на что&gt; — красное/чёрное/зеро/чёт/нечёт/1-18/19-36/дюжина/число 0-36
/dice &lt;ставка&gt; — кубик против бота (ничья — возврат 80%)
/crash &lt;ставка&gt; [авто] — множитель растёт, успей забрать
/mines &lt;ставка&gt; [мин 1-24] — открывай клетки, не наступи на мину

<b>⚔️ Против друзей</b>
/duel &lt;ставка&gt; — открытая дуэль на монетке, любой может принять
/battle &lt;ставка&gt; — лобби на {config.BATTLE_LOBBY_TIME} сек, шанс победы = твоя доля банка
/battle — присоединиться к активному лобби (той же командой со своей ставкой)

<b>📊 Профиль и топы</b>
/profile (/me) — карточка игрока
/stats [@ник] — подробная статистика по играм
/history — последние 10 игр
/top — топы: богачи, профит, сливатели, обороты, самые жирные куши, попрошайки

<b>💵 Ставку можно писать как угодно:</b>
<code>100</code> · <code>5k</code> · <code>2.5кк</code> · <code>50%</code> · <code>все</code> · <code>половина</code>

<b>🛠 Админ:</b> /admin — список админ-команд

Лимиты ставок: от {money(config.MIN_BET)} до {money(config.MAX_BET)}"""


@router.message(CommandStart())
@router.message(Command("menu", "меню"))
async def cmd_start(message: Message) -> None:
    await message.reply(WELCOME, reply_markup=kb.main_menu())


@router.message(Command("help", "помощь", "команды"))
async def cmd_help(message: Message) -> None:
    await message.reply(HELP, reply_markup=BACK_KB)


@router.message(Command("balance", "bal", "b", "баланс"))
async def cmd_balance(message: Message) -> None:
    row = await db.get_user(message.from_user.id)
    bal = int(row["balance"])
    await message.reply(
        f"{u.display_name(message.from_user)}, на счету <b>{money(bal)}</b>\n"
        f"Ранг: {gl.rank_for(bal)}"
    )


def _profile_text(row, rank_money: int, rank_profit: int) -> str:
    bal = int(row["balance"])
    played = int(row["games_played"])
    wins = int(row["games_won"])
    winrate = (wins / played * 100) if played else 0.0
    profit = int(row["total_won"]) - int(row["total_lost"])
    sign = "🟢 +" if profit >= 0 else "🔴 −"
    return (
        f"👤 <b>{u.row_name(row)}</b>\n"
        f"{gl.rank_for(bal)}\n\n"
        f"💰 Баланс: <b>{money(bal)}</b>  (#{rank_money} в топе)\n"
        f"{sign}{money(abs(profit))} — чистый итог  (#{rank_profit})\n\n"
        f"🎮 Игр сыграно: <b>{played}</b>\n"
        f"🏅 Побед: <b>{wins}</b> ({winrate:.1f}%)\n"
        f"🎰 Всего поставлено: {money(row['total_wagered'])}\n"
        f"📈 Всего выиграно: {money(row['total_won'])}\n"
        f"📉 Всего слито: {money(row['total_lost'])}\n"
        f"🍀 Самый жирный куш: {money(row['biggest_win'])}\n"
        f"💀 Самый больной проигрыш: {money(row['biggest_loss'])}\n"
        f"🥺 Попрошайничал: {row['beg_count']} раз(а) на {money(row['beg_total'])}"
    )


@router.message(Command("profile", "me", "профиль", "я"))
async def cmd_profile(message: Message) -> None:
    target = message.from_user.id
    if message.reply_to_message and message.reply_to_message.from_user \
            and not message.reply_to_message.from_user.is_bot:
        target = message.reply_to_message.from_user.id
    row = await db.get_user(target)
    if row is None:
        await message.reply("Этот игрок ещё ни разу не заходил в казино.")
        return
    rm = await db.user_rank(target, "balance")
    rp = await db.user_rank(target, "profit")
    await message.reply(_profile_text(row, rm, rp))


GAME_TITLES = {
    "slots": "🎰 Слоты", "roulette": "🎡 Рулетка", "dice": "🎲 Кости",
    "crash": "🚀 Краш", "mines": "💣 Мины", "duel": "🪙 Дуэль", "battle": "⚔️ Битва ставок",
}


async def _resolve_target(message: Message) -> int | None:
    if message.reply_to_message and message.reply_to_message.from_user \
            and not message.reply_to_message.from_user.is_bot:
        return message.reply_to_message.from_user.id
    parts = (message.text or "").split()
    if len(parts) > 1:
        arg = parts[1].strip()
        if arg.lstrip("-").isdigit():
            return int(arg)
        row = await db.find_user_by_username(arg)
        if row:
            return int(row["user_id"])
        return None
    return message.from_user.id


@router.message(Command("stats", "стата", "статистика"))
async def cmd_stats(message: Message) -> None:
    target = await _resolve_target(message)
    if target is None:
        await message.reply("Не нашёл такого игрока. Он должен хоть раз написать боту.")
        return
    row = await db.get_user(target)
    if row is None:
        await message.reply("Этот игрок ещё ни разу не играл.")
        return

    lines = [f"📊 <b>Статистика — {u.row_name(row)}</b>\n"]
    breakdown = await db.user_game_breakdown(target)
    if not breakdown:
        lines.append("Пока ни одной игры. Начни с /slots 100")
    else:
        for r in breakdown:
            played = int(r["played"])
            wins = int(r["wins"])
            profit = int(r["profit"])
            sign = "🟢 +" if profit >= 0 else "🔴 −"
            lines.append(
                f"{GAME_TITLES.get(r['game'], r['game'])}: {played} игр, "
                f"побед {wins} ({wins / played * 100:.0f}%)\n"
                f"    оборот {money(r['wagered'])}, итог {sign}{money(abs(profit))}"
            )
    bal = int(row["balance"])
    total_profit = int(row["total_won"]) - int(row["total_lost"])
    lines.append(
        f"\n<b>Итого:</b> {money(bal)} на руках, "
        f"чистыми {'+' if total_profit >= 0 else '−'}{money(abs(total_profit))}"
    )
    await message.reply("\n".join(lines))


@router.message(Command("history", "история", "log"))
async def cmd_history(message: Message) -> None:
    rows = await db.last_games(message.from_user.id, 10)
    if not rows:
        await message.reply("История пуста. Сыграй что-нибудь: /slots 100")
        return
    lines = ["🧾 <b>Последние 10 игр</b>\n"]
    for r in rows:
        profit = int(r["profit"])
        sign = "🟢 +" if profit > 0 else ("⚪️ " if profit == 0 else "🔴 −")
        lines.append(
            f"{GAME_TITLES.get(r['game'], r['game'])} · ставка {money(r['bet'])} · "
            f"{sign}{money(abs(profit))}" + (f" · {r['result']}" if r["result"] else "")
        )
    await message.reply("\n".join(lines))


# ── Кнопки главного меню ────────────────────────────────────────────────────
MENU_HINTS = {
    "slots": "🎰 <b>Слоты</b>\nКоманда: <code>/slots 100</code>\n\n"
             "3 одинаковых символа: 🍒 x5 · 🍋 x8 · 🍊 x12 · 🔔 x25 · ⭐ x60 · 💎 x150 · 7️⃣ x1000\n"
             "Пара: x1.05 (пара 💎 — x3, пара 7️⃣ — x5)",
    "roulette": "🎡 <b>Рулетка</b>\nКоманда: <code>/roulette 100 красное</code>\n\n"
                "🔴 красное / ⚫ чёрное — x2\nчёт / нечёт — x2\n1-18 / 19-36 — x2\n"
                "дюжина (д1/д2/д3) — x3\nконкретное число 0-36 — x36\n🟢 зеро — x36",
    "dice": "🎲 <b>Кости</b>\nКоманда: <code>/dice 100</code>\n\n"
            "Твой кубик против кубика бота. Больше — x2, ничья — возврат 80%.",
    "crash": "🚀 <b>Краш</b>\nКоманда: <code>/crash 100</code> или <code>/crash 100 2.5</code>\n\n"
             "Множитель растёт, в любой момент может рвануть. Жми «Забрать» вовремя.\n"
             "Второй аргумент — авто-кэшаут.",
    "mines": "💣 <b>Мины</b>\nКоманда: <code>/mines 100 3</code>\n\n"
             "Поле 5x5, выбери сколько мин (1-24). Каждая безопасная клетка поднимает множитель.",
    "pvp": "⚔️ <b>PvP</b>\n\n🪙 <code>/duel 500</code> — дуэль на монетке, побеждает один\n"
           "⚔️ <code>/battle 500</code> — битва ставок: все скидываются в банк, "
           "шанс победы = доля твоей ставки в банке. Победитель забирает всё.",
}


BACK_KB = InlineKeyboardMarkup(inline_keyboard=[[
    InlineKeyboardButton(text="⬅️ Назад в меню", callback_data="menu:back")
]])


@router.callback_query(F.data.startswith("menu:"))
async def cb_menu(call: CallbackQuery) -> None:
    """Кнопки меню редактируют само сообщение и НИЧЕГО не пишут в чат заново."""
    what = call.data.split(":", 1)[1]

    if what == "back":
        text, markup = WELCOME, kb.main_menu()
    elif what == "help":
        text, markup = HELP, BACK_KB
    elif what == "profile":
        row = await db.get_user(call.from_user.id)
        rm = await db.user_rank(call.from_user.id, "balance")
        rp = await db.user_rank(call.from_user.id, "profit")
        text, markup = _profile_text(row, rm, rp), BACK_KB
    elif what == "top":
        from handlers.tops import render_top
        text, markup = await render_top("balance")
    elif what in MENU_HINTS:
        text, markup = MENU_HINTS[what], BACK_KB
    else:
        await call.answer()
        return

    try:
        await call.message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest:
        pass
    await call.answer()
