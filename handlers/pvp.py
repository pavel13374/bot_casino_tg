# -*- coding: utf-8 -*-
"""PvP: дуэль на монетке 1 на 1 и «битва ставок» на весь чат."""
from __future__ import annotations

import asyncio
import itertools
import random
from dataclasses import dataclass, field

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import config
import database as db
import gamelogic as gl
import utils as u
from utils import money

router = Router(name="pvp")
_ids = itertools.count(1)


# ══════════════════════════════════ ДУЭЛЬ ═══════════════════════════════════
@dataclass
class Duel:
    sid: str
    chat_id: int
    host_id: int
    host_name: str
    bet: int
    message_id: int | None = None
    done: bool = False


_duels: dict[str, Duel] = {}


def _duel_kb(sid: str, bet: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=f"🪙 Принять ({money(bet)})", callback_data=f"duel:{sid}:join"),
        InlineKeyboardButton(text="✖️ Отмена", callback_data=f"duel:{sid}:cancel"),
    ]])


@router.message(Command("duel", "coinflip", "cf", "дуэль", "монетка"))
async def cmd_duel(message: Message, command: CommandObject) -> None:
    uid = message.from_user.id
    for d in _duels.values():
        if d.host_id == uid and not d.done:
            await message.reply("У тебя уже висит открытая дуэль. Дождись соперника или отмени её.")
            return
    try:
        bet = await u.take_bet(uid, (command.args or "").split()[0] if command.args else None, "duel")
    except u.BetError as e:
        await message.reply(f"❌ {e}\n\nПример: <code>/duel 500</code>")
        return

    sid = str(next(_ids))
    duel = Duel(sid, message.chat.id, uid, u.display_name(message.from_user), bet)
    _duels[sid] = duel
    msg = await message.answer(
        f"🪙 <b>ДУЭЛЬ НА МОНЕТКЕ</b>\n\n"
        f"{u.mention(uid, message.from_user.full_name)} ставит <b>{money(bet)}</b>\n"
        f"Победитель забирает <b>{money(bet * 2)}</b>. Шанс 50/50.\n\n"
        f"Кто примет? 👇\n<i>Дуэль сгорит через {u.human_time(config.DUEL_TTL)}</i>",
        reply_markup=_duel_kb(sid, bet),
    )
    duel.message_id = msg.message_id
    asyncio.create_task(_duel_expire(msg, duel))


async def _duel_expire(msg: Message, duel: Duel) -> None:
    await asyncio.sleep(config.DUEL_TTL)
    if duel.done:
        return
    duel.done = True
    _duels.pop(duel.sid, None)
    await db.credit(duel.host_id, duel.bet, kind="refund", meta="duel_expired")
    try:
        await msg.edit_text(
            f"🪙 <b>Дуэль от {duel.host_name} на {money(duel.bet)} сгорела</b>\n"
            f"Никто не решился. Ставка возвращена.",
            reply_markup=None,
        )
    except TelegramBadRequest:
        pass


@router.callback_query(F.data.startswith("duel:"))
async def cb_duel(call: CallbackQuery) -> None:
    _, sid, action = call.data.split(":", 2)
    duel = _duels.get(sid)
    if duel is None or duel.done:
        await call.answer("Эта дуэль уже неактуальна")
        return

    if action == "cancel":
        if call.from_user.id != duel.host_id and not await db.is_admin(call.from_user.id):
            await call.answer("Отменить может только создатель", show_alert=True)
            return
        duel.done = True
        _duels.pop(sid, None)
        await db.credit(duel.host_id, duel.bet, kind="refund", meta="duel_cancel")
        await call.message.edit_text(
            f"🪙 Дуэль от {duel.host_name} на {money(duel.bet)} отменена. Ставка возвращена.",
            reply_markup=None,
        )
        await call.answer()
        return

    # join
    uid = call.from_user.id
    if uid == duel.host_id:
        await call.answer("Сам с собой? Не выйдет 🙃", show_alert=True)
        return
    balance = await db.get_balance(uid)
    if balance < duel.bet:
        await call.answer(f"Не хватает денег. Нужно {money(duel.bet)}, у тебя {money(balance)}",
                          show_alert=True)
        return
    if not await db.debit(uid, duel.bet, kind="bet", meta="duel"):
        await call.answer("Не хватает денег", show_alert=True)
        return

    duel.done = True
    _duels.pop(sid, None)
    await call.answer("Погнали!")

    challenger_name = u.display_name(call.from_user)
    host_side, chal_side = "🦅 Орёл", "💰 Решка"
    try:
        await call.message.edit_text(
            f"🪙 <b>ДУЭЛЬ</b> на {money(duel.bet)}\n\n"
            f"{duel.host_name} ({host_side})\n"
            f"    ⚔️ VS ⚔️\n"
            f"{challenger_name} ({chal_side})\n\n"
            f"Монетка в воздухе… 🪙",
            reply_markup=None,
        )
    except TelegramBadRequest:
        pass
    await asyncio.sleep(2.2)

    host_wins = random.random() < 0.5
    win_id, win_name = (duel.host_id, duel.host_name) if host_wins else (uid, challenger_name)
    lose_id, lose_name = (uid, challenger_name) if host_wins else (duel.host_id, duel.host_name)
    pot = duel.bet * 2

    await db.credit(win_id, pot, kind="win", meta="duel")
    await db.record_game(win_id, "duel", duel.bet, pot, f"победа над {lose_name}", duel.chat_id)
    await db.record_game(lose_id, "duel", duel.bet, 0, f"поражение от {win_name}", duel.chat_id)
    win_bal = await db.get_balance(win_id)

    try:
        await call.message.edit_text(
            f"🪙 <b>ДУЭЛЬ</b> на {money(duel.bet)}\n\n"
            f"Выпало: <b>{host_side if host_wins else chal_side}</b>\n\n"
            f"🏆 Победил <b>{win_name}</b> и забрал <b>{money(pot)}</b>\n"
            f"💀 {lose_name} потерял {money(duel.bet)}\n\n"
            f"💼 Баланс победителя: {money(win_bal)}",
            reply_markup=None,
        )
    except TelegramBadRequest:
        pass


# ═══════════════════════════════ БИТВА СТАВОК ═══════════════════════════════
@dataclass
class Battle:
    chat_id: int
    host_id: int
    players: dict[int, int] = field(default_factory=dict)   # user_id -> ставка
    names: dict[int, str] = field(default_factory=dict)
    message_id: int | None = None
    done: bool = False
    started_at: float = 0.0


_battles: dict[int, Battle] = {}   # chat_id -> лобби


def _battle_kb(chat_id: int, bet_hint: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"➕ Войти за {money(bet_hint)}",
                              callback_data=f"battle:{chat_id}:join")],
        [InlineKeyboardButton(text="▶️ Начать", callback_data=f"battle:{chat_id}:start"),
         InlineKeyboardButton(text="✖️ Отмена", callback_data=f"battle:{chat_id}:cancel")],
    ])


def _battle_text(b: Battle, seconds_left: int | None = None) -> str:
    pot = sum(b.players.values())
    lines = [
        "⚔️ <b>БИТВА СТАВОК</b>",
        "",
        f"🏦 Банк: <b>{money(pot)}</b>",
        f"👥 Участников: <b>{len(b.players)}</b>",
        "",
    ]
    for uid, bet in sorted(b.players.items(), key=lambda x: -x[1]):
        chance = bet / pot * 100 if pot else 0
        lines.append(f"{u.bar(chance, 100, 8)} <b>{chance:5.1f}%</b> · "
                     f"{u.mention(uid, b.names[uid])} — {money(bet)}")
    lines += [
        "",
        "<i>Чем больше ставка — тем выше шанс. Победитель забирает весь банк.</i>",
        f"Зайти со своей суммой: <code>/battle 1000</code>",
    ]
    if seconds_left is not None:
        lines.append(f"⏱ До старта: <b>{seconds_left} сек</b>")
    return "\n".join(lines)


@router.message(Command("battle", "war", "битва", "банк", "jackpot"))
async def cmd_battle(message: Message, command: CommandObject) -> None:
    uid = message.from_user.id
    chat_id = message.chat.id
    raw = (command.args or "").split()[0] if command.args else None
    b = _battles.get(chat_id)

    if b and not b.done:
        if uid in b.players:
            await message.reply("Ты уже в битве. Дождись старта.")
            return
        try:
            bet = await u.take_bet(uid, raw, "battle")
        except u.BetError as e:
            await message.reply(f"❌ {e}")
            return
        b.players[uid] = bet
        b.names[uid] = u.display_name(message.from_user)
        await _battle_refresh(message.bot, b)
        await message.reply(f"⚔️ {u.display_name(message.from_user)} в игре со ставкой {money(bet)}")
        return

    try:
        bet = await u.take_bet(uid, raw, "battle")
    except u.BetError as e:
        await message.reply(
            f"❌ {e}\n\n⚔️ <b>Битва ставок</b>: <code>/battle 500</code>\n"
            f"Все скидываются в банк, шанс победы = доля твоей ставки. Победитель забирает всё."
        )
        return

    b = Battle(chat_id=chat_id, host_id=uid)
    b.players[uid] = bet
    b.names[uid] = u.display_name(message.from_user)
    _battles[chat_id] = b
    msg = await message.answer(_battle_text(b, config.BATTLE_LOBBY_TIME),
                               reply_markup=_battle_kb(chat_id, bet))
    b.message_id = msg.message_id
    asyncio.create_task(_battle_timer(message.bot, b))


async def _battle_refresh(bot: Bot, b: Battle, seconds_left: int | None = None) -> None:
    if b.done or b.message_id is None:
        return
    hint = max(b.players.values()) if b.players else config.MIN_BET
    try:
        await bot.edit_message_text(
            chat_id=b.chat_id, message_id=b.message_id,
            text=_battle_text(b, seconds_left), reply_markup=_battle_kb(b.chat_id, hint),
        )
    except TelegramBadRequest:
        pass


async def _battle_timer(bot: Bot, b: Battle) -> None:
    total = config.BATTLE_LOBBY_TIME
    for left in range(total, 0, -10):
        await asyncio.sleep(min(10, left))
        if b.done:
            return
        await _battle_refresh(bot, b, max(0, left - 10))
    await _battle_run(bot, b)


async def _battle_run(bot: Bot, b: Battle) -> None:
    if b.done:
        return
    b.done = True
    _battles.pop(b.chat_id, None)

    if len(b.players) < config.BATTLE_MIN_PLAYERS:
        for uid, bet in b.players.items():
            await db.credit(uid, bet, kind="refund", meta="battle_no_players")
        try:
            await bot.edit_message_text(
                chat_id=b.chat_id, message_id=b.message_id,
                text="⚔️ <b>Битва отменена</b> — никто не пришёл. Ставки возвращены.",
                reply_markup=None,
            )
        except TelegramBadRequest:
            pass
        return

    pot = sum(b.players.values())
    entries = list(b.players.items())
    winner = gl.battle_winner(entries)

    try:
        await bot.edit_message_text(
            chat_id=b.chat_id, message_id=b.message_id,
            text=_battle_text(b) + "\n\n🎲 <b>Крутим колесо…</b>", reply_markup=None,
        )
    except TelegramBadRequest:
        pass
    await asyncio.sleep(2.5)

    await db.credit(winner, pot, kind="win", meta="battle")
    for uid, bet in entries:
        if uid == winner:
            await db.record_game(uid, "battle", bet, pot, f"забрал банк {pot}", b.chat_id)
        else:
            await db.record_game(uid, "battle", bet, 0, f"проиграл {b.names[winner]}", b.chat_id)

    chance = b.players[winner] / pot * 100
    win_bal = await db.get_balance(winner)
    losers = "\n".join(
        f"💀 {u.mention(uid, b.names[uid])} — −{money(bet)}"
        for uid, bet in sorted(entries, key=lambda x: -x[1]) if uid != winner
    )
    try:
        await bot.edit_message_text(
            chat_id=b.chat_id, message_id=b.message_id,
            text=(f"⚔️ <b>БИТВА СТАВОК ОКОНЧЕНА</b>\n\n"
                  f"🏦 Банк: <b>{money(pot)}</b>\n"
                  f"👥 Игроков: {len(entries)}\n\n"
                  f"🏆 Победил {u.mention(winner, b.names[winner])} "
                  f"(шанс был {chance:.1f}%)\n"
                  f"Забирает <b>{money(pot)}</b>, профит "
                  f"<b>+{money(pot - b.players[winner])}</b>\n"
                  f"💼 Баланс: {money(win_bal)}\n\n{losers}"),
            reply_markup=None,
        )
    except TelegramBadRequest:
        pass


@router.callback_query(F.data.startswith("battle:"))
async def cb_battle(call: CallbackQuery, bot: Bot) -> None:
    _, chat_id_raw, action = call.data.split(":", 2)
    chat_id = int(chat_id_raw)
    b = _battles.get(chat_id)
    if b is None or b.done:
        await call.answer("Битва уже закончилась")
        return
    uid = call.from_user.id

    if action == "cancel":
        if uid != b.host_id and not await db.is_admin(uid):
            await call.answer("Отменить может только создатель", show_alert=True)
            return
        b.done = True
        _battles.pop(chat_id, None)
        for pid, bet in b.players.items():
            await db.credit(pid, bet, kind="refund", meta="battle_cancel")
        await call.message.edit_text("⚔️ Битва отменена, все ставки возвращены.", reply_markup=None)
        await call.answer()
        return

    if action == "start":
        if uid != b.host_id and not await db.is_admin(uid):
            await call.answer("Стартовать может только создатель", show_alert=True)
            return
        if len(b.players) < config.BATTLE_MIN_PLAYERS:
            await call.answer("Нужно минимум 2 участника", show_alert=True)
            return
        await call.answer("Поехали!")
        await _battle_run(bot, b)
        return

    # join
    if uid in b.players:
        await call.answer("Ты уже в битве", show_alert=True)
        return
    bet = max(b.players.values()) if b.players else config.MIN_BET
    balance = await db.get_balance(uid)
    if balance < bet:
        await call.answer(f"Нужно {money(bet)}, у тебя {money(balance)}. "
                          f"Зайди со своей суммой: /battle {balance}", show_alert=True)
        return
    if not await db.debit(uid, bet, kind="bet", meta="battle"):
        await call.answer("Не хватает денег", show_alert=True)
        return
    b.players[uid] = bet
    b.names[uid] = u.display_name(call.from_user)
    await _battle_refresh(bot, b)
    await call.answer(f"Ты в игре: {money(bet)}")
