# -*- coding: utf-8 -*-
"""Игры на одного: слоты, рулетка, кости, краш, мины."""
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
import keyboards as kb
import utils as u
from utils import money

router = Router(name="games")
_ids = itertools.count(1)


def _sid() -> str:
    return str(next(_ids))


def _result_line(bet: int, payout: int, balance: int) -> str:
    profit = payout - bet
    if profit > 0:
        head = f"🟢 <b>+{money(profit)}</b>"
    elif profit == 0:
        head = "⚪️ <b>Ставка вернулась</b>"
    else:
        head = f"🔴 <b>−{money(-profit)}</b>"
    return f"{head}\n💼 Баланс: <b>{money(balance)}</b>"


# ═══════════════════════════════════ СЛОТЫ ══════════════════════════════════
async def play_slots(message: Message, uid: int, name: str, raw_bet: str | None) -> None:
    try:
        bet = await u.take_bet(uid, raw_bet, "slots")
    except u.BetError as e:
        await message.reply(f"❌ {e}\n\nПример: <code>/slots 100</code>")
        return

    reels, payout, label = gl.slots_spin(bet)
    msg = await message.reply(f"🎰 <b>{name}</b> крутит на {money(bet)}\n\n"
                              f"┃ ❓ ┃ ❓ ┃ ❓ ┃")
    shown = ["❓", "❓", "❓"]
    for i in range(3):
        await asyncio.sleep(0.7)
        shown[i] = reels[i]
        try:
            await msg.edit_text(
                f"🎰 <b>{name}</b> крутит на {money(bet)}\n\n"
                f"┃ {shown[0]} ┃ {shown[1]} ┃ {shown[2]} ┃"
            )
        except TelegramBadRequest:
            pass

    if payout:
        await db.credit(uid, payout, kind="win", meta="slots")
    balance = await db.get_balance(uid)
    await db.record_game(uid, "slots", bet, payout, label, message.chat.id)

    try:
        await msg.edit_text(
            f"🎰 <b>{name}</b> — ставка {money(bet)}\n\n"
            f"┃ {reels[0]} ┃ {reels[1]} ┃ {reels[2]} ┃\n\n"
            f"{label}\n{_result_line(bet, payout, balance)}",
            reply_markup=kb.repeat_kb("slots", bet),
        )
    except TelegramBadRequest:
        pass


@router.message(Command("slots", "slot", "слоты", "казик"))
async def cmd_slots(message: Message, command: CommandObject) -> None:
    await play_slots(message, message.from_user.id, u.display_name(message.from_user),
                     (command.args or "").split()[0] if command.args else None)


# ══════════════════════════════════ РУЛЕТКА ═════════════════════════════════
ROULETTE_HELP = (
    "🎡 <b>Рулетка</b>\n<code>/roulette 100 красное</code>\n\n"
    "Ставить можно на:\n"
    "🔴 <code>красное</code> / ⚫ <code>черное</code> — x2\n"
    "<code>чет</code> / <code>нечет</code> — x2\n"
    "<code>1-18</code> / <code>19-36</code> — x2\n"
    "<code>д1</code> / <code>д2</code> / <code>д3</code> (дюжины) — x3\n"
    "🟢 <code>зеро</code> или число <code>0</code>-<code>36</code> — x36"
)


async def play_roulette(message: Message, uid: int, name: str,
                        raw_bet: str | None, raw_pick: str | None) -> None:
    pick = gl.parse_roulette_bet(raw_pick or "")
    if pick is None:
        await message.reply(ROULETTE_HELP)
        return
    kind, number = pick
    try:
        bet = await u.take_bet(uid, raw_bet, "roulette")
    except u.BetError as e:
        await message.reply(f"❌ {e}\n\n{ROULETTE_HELP}")
        return

    pick_label = f"число {number}" if kind == "number" else gl.BET_LABELS[kind]
    msg = await message.reply(
        f"🎡 <b>{name}</b> ставит {money(bet)} на <b>{pick_label}</b>\n\nШарик крутится… 🌀"
    )
    rolled = random.randint(0, 36)
    for _ in range(3):
        await asyncio.sleep(0.6)
        fake = random.randint(0, 36)
        try:
            await msg.edit_text(
                f"🎡 <b>{name}</b> ставит {money(bet)} на <b>{pick_label}</b>\n\n"
                f"🌀 {gl.roulette_emoji(fake)} <b>{fake}</b> …"
            )
        except TelegramBadRequest:
            pass
    await asyncio.sleep(0.5)

    payout, mult = gl.roulette_payout(kind, number, rolled, bet)
    if payout:
        await db.credit(uid, payout, kind="win", meta="roulette")
    balance = await db.get_balance(uid)
    result = f"{rolled} {gl.roulette_emoji(rolled)}"
    await db.record_game(uid, "roulette", bet, payout, result, message.chat.id)

    verdict = f"✅ Зашло! x{mult:g}" if payout else "❌ Не зашло"
    extra = raw_pick or ""
    try:
        await msg.edit_text(
            f"🎡 <b>{name}</b> — ставка {money(bet)} на <b>{pick_label}</b>\n\n"
            f"🎯 Выпало: <b>{rolled}</b> {gl.roulette_emoji(rolled)}\n\n"
            f"{verdict}\n{_result_line(bet, payout, balance)}",
            reply_markup=kb.repeat_kb("roulette", bet, extra),
        )
    except TelegramBadRequest:
        pass


@router.message(Command("roulette", "rou", "r", "рулетка"))
async def cmd_roulette(message: Message, command: CommandObject) -> None:
    args = (command.args or "").split()
    raw_bet = args[0] if args else None
    raw_pick = args[1] if len(args) > 1 else None
    await play_roulette(message, message.from_user.id, u.display_name(message.from_user),
                        raw_bet, raw_pick)


# ═══════════════════════════════════ КОСТИ ══════════════════════════════════
async def play_dice(message: Message, bot: Bot, uid: int, name: str, raw_bet: str | None) -> None:
    try:
        bet = await u.take_bet(uid, raw_bet, "dice")
    except u.BetError as e:
        await message.reply(f"❌ {e}\n\nПример: <code>/dice 100</code>")
        return

    await message.reply(f"🎲 <b>{name}</b> играет в кости на {money(bet)}")
    m1 = await bot.send_dice(message.chat.id, emoji="🎲")
    await asyncio.sleep(3.2)
    m2 = await bot.send_dice(message.chat.id, emoji="🎲")
    await asyncio.sleep(3.8)

    player = m1.dice.value
    dealer = m2.dice.value
    payout, outcome = gl.dice_outcome(player, dealer, bet)
    if payout:
        await db.credit(uid, payout, kind="win", meta="dice")
    balance = await db.get_balance(uid)
    label = {"win": "🏆 Твой бросок сильнее!", "push": "🤝 Ничья — возврат 80%",
             "lose": "😞 Бот выбросил больше"}[outcome]
    await db.record_game(uid, "dice", bet, payout, f"{player} vs {dealer}", message.chat.id)

    await message.answer(
        f"🎲 <b>{name}</b>: {player}   vs   Бот: {dealer}\n\n"
        f"{label}\n{_result_line(bet, payout, balance)}",
        reply_markup=kb.repeat_kb("dice", bet),
    )


@router.message(Command("dice", "d", "кости", "кубик"))
async def cmd_dice(message: Message, command: CommandObject, bot: Bot) -> None:
    await play_dice(message, bot, message.from_user.id, u.display_name(message.from_user),
                    (command.args or "").split()[0] if command.args else None)


# ═══════════════════════════════════ КРАШ ═══════════════════════════════════
@dataclass
class CrashSession:
    sid: str
    user_id: int
    name: str
    bet: int
    point: float
    auto: float | None = None
    cashed: float | None = None
    done: bool = False


_crash: dict[str, CrashSession] = {}


def _crash_kb(sid: str, mult: float) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=f"💰 ЗАБРАТЬ x{mult:.2f}", callback_data=f"crash:{sid}")
    ]])


@router.message(Command("crash", "краш", "ракета"))
async def cmd_crash(message: Message, command: CommandObject) -> None:
    uid = message.from_user.id
    args = (command.args or "").split()
    if u.busy_with(uid):
        await message.reply(f"⏳ Ты уже в игре: {u.busy_with(uid)}. Доиграй сначала.")
        return
    try:
        bet = await u.take_bet(uid, args[0] if args else None, "crash")
    except u.BetError as e:
        await message.reply(f"❌ {e}\n\nПример: <code>/crash 100</code> или "
                            f"<code>/crash 100 2.5</code> (авто-кэшаут)")
        return

    auto = None
    if len(args) > 1:
        try:
            auto = float(args[1].replace(",", ".").lstrip("xх"))
            if auto < 1.01:
                auto = None
        except ValueError:
            auto = None

    sid = _sid()
    ses = CrashSession(sid, uid, u.display_name(message.from_user), bet, gl.crash_point(), auto)
    _crash[sid] = ses
    u.set_busy(uid, "🚀 Краш")

    auto_line = f"\n🤖 Авто-кэшаут: <b>x{auto:.2f}</b>" if auto else ""
    msg = await message.reply(
        f"🚀 <b>{ses.name}</b> запускает ракету на {money(bet)}{auto_line}\n\n"
        f"Множитель: <b>x1.00</b>\n{'▁' * 12}",
        reply_markup=None if auto else _crash_kb(sid, 1.0),
    )
    asyncio.create_task(_crash_loop(msg, ses))


async def _crash_loop(msg: Message, ses: CrashSession) -> None:
    try:
        rocket = ["🚀", "🛸", "🌕"]
        for i, mult in enumerate(gl.CRASH_STEPS):
            await asyncio.sleep(config.CRASH_TICK)
            if ses.done:
                return
            if ses.cashed:
                break
            if mult >= ses.point:
                await _crash_finish(msg, ses, crashed=True)
                return
            if ses.auto and mult >= ses.auto:
                ses.cashed = ses.auto if ses.auto <= mult else mult
                break
            trail = "▁" * max(0, 12 - i - 1)
            emoji = rocket[min(i // 9, 2)]
            auto_line = f"\n🤖 Авто: x{ses.auto:.2f}" if ses.auto else ""
            try:
                await msg.edit_text(
                    f"🚀 <b>{ses.name}</b> · ставка {money(ses.bet)}{auto_line}\n\n"
                    f"Множитель: <b>x{mult:.2f}</b>\n"
                    f"Выигрыш сейчас: <b>{money(int(ses.bet * mult))}</b>\n{emoji}{trail}",
                    reply_markup=None if ses.auto else _crash_kb(ses.sid, mult),
                )
            except TelegramBadRequest:
                pass
        else:
            ses.cashed = ses.cashed or gl.CRASH_STEPS[-1]
        await _crash_finish(msg, ses, crashed=False)
    finally:
        u.clear_busy(ses.user_id)
        _crash.pop(ses.sid, None)


async def _crash_finish(msg: Message, ses: CrashSession, *, crashed: bool) -> None:
    if ses.done:
        return
    ses.done = True
    u.clear_busy(ses.user_id)
    _crash.pop(ses.sid, None)

    if crashed:
        payout = 0
        head = f"💥 <b>ВЗРЫВ на x{ses.point:.2f}</b>\nСтавка сгорела."
        result = f"crash x{ses.point:.2f}"
    else:
        mult = float(ses.cashed or 1.0)
        payout = int(ses.bet * mult)
        await db.credit(ses.user_id, payout, kind="win", meta="crash")
        head = (f"💰 <b>Забрал на x{mult:.2f}</b>\n"
                f"<i>Рвануло бы на x{ses.point:.2f}</i>")
        result = f"x{mult:.2f}"

    balance = await db.get_balance(ses.user_id)
    await db.record_game(ses.user_id, "crash", ses.bet, payout, result, msg.chat.id)
    try:
        await msg.edit_text(
            f"🚀 <b>{ses.name}</b> · ставка {money(ses.bet)}\n\n"
            f"{head}\n\n{_result_line(ses.bet, payout, balance)}",
            reply_markup=kb.repeat_kb("crash", ses.bet),
        )
    except TelegramBadRequest:
        pass


@router.callback_query(F.data.startswith("crash:"))
async def cb_crash(call: CallbackQuery) -> None:
    sid = call.data.split(":", 1)[1]
    ses = _crash.get(sid)
    if ses is None:
        await call.answer("Раунд уже закончен", show_alert=False)
        return
    if call.from_user.id != ses.user_id:
        await call.answer("Это не твоя ракета 🙃", show_alert=True)
        return
    if ses.cashed or ses.done:
        await call.answer("Уже забрал")
        return
    # текущий множитель берём из кнопки — она всегда соответствует показанному
    try:
        text = call.message.reply_markup.inline_keyboard[0][0].text
        mult = float(text.split("x")[-1])
    except (AttributeError, IndexError, ValueError):
        mult = 1.0
    if mult >= ses.point:
        await call.answer("Поздно! 💥")
        return
    ses.cashed = mult
    await call.answer(f"Забрал x{mult:.2f} 💰")


# ═══════════════════════════════════ МИНЫ ═══════════════════════════════════
@dataclass
class MinesSession:
    sid: str
    user_id: int
    name: str
    bet: int
    mines: int
    bombs: set[int]
    opened: set[int] = field(default_factory=set)
    done: bool = False


_mines: dict[str, MinesSession] = {}


def _mines_kb(ses: MinesSession, reveal: bool = False) -> InlineKeyboardMarkup:
    rows = []
    for r in range(5):
        row = []
        for c in range(5):
            idx = r * 5 + c
            if reveal:
                text = "💣" if idx in ses.bombs else ("💎" if idx in ses.opened else "▫️")
            elif idx in ses.opened:
                text = "💎"
            else:
                text = "⬜️"
            row.append(InlineKeyboardButton(
                text=text,
                callback_data="mines:none" if (reveal or idx in ses.opened)
                else f"mines:{ses.sid}:{idx}",
            ))
        rows.append(row)
    if not reveal and ses.opened:
        mult = gl.mines_multiplier(ses.mines, len(ses.opened))
        rows.append([InlineKeyboardButton(
            text=f"💰 ЗАБРАТЬ {money(int(ses.bet * mult))} (x{mult:.2f})",
            callback_data=f"mines:{ses.sid}:cash",
        )])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _mines_text(ses: MinesSession, extra: str = "") -> str:
    opened = len(ses.opened)
    mult = gl.mines_multiplier(ses.mines, opened)
    nxt = gl.mines_multiplier(ses.mines, opened + 1) if opened + 1 <= 25 - ses.mines else None
    lines = [
        f"💣 <b>Мины</b> · {ses.name}",
        f"Ставка: {money(ses.bet)} · мин на поле: <b>{ses.mines}</b>",
        f"Открыто: <b>{opened}</b> · множитель: <b>x{mult:.2f}</b>",
    ]
    if nxt:
        lines.append(f"Следующая клетка: x{nxt:.2f}")
    if extra:
        lines.append("")
        lines.append(extra)
    return "\n".join(lines)


@router.message(Command("mines", "mine", "мины", "сапер", "сапёр"))
async def cmd_mines(message: Message, command: CommandObject) -> None:
    uid = message.from_user.id
    args = (command.args or "").split()
    if u.busy_with(uid):
        await message.reply(f"⏳ Ты уже в игре: {u.busy_with(uid)}. Доиграй сначала.")
        return

    mines = config.MINES_DEFAULT
    if len(args) > 1 and args[1].isdigit():
        mines = max(1, min(24, int(args[1])))

    try:
        bet = await u.take_bet(uid, args[0] if args else None, "mines")
    except u.BetError as e:
        await message.reply(f"❌ {e}\n\nПример: <code>/mines 100 3</code> (ставка и число мин 1-24)")
        return

    sid = _sid()
    ses = MinesSession(sid, uid, u.display_name(message.from_user), bet, mines,
                       set(random.sample(range(25), mines)))
    _mines[sid] = ses
    u.set_busy(uid, "💣 Мины")
    await message.reply(_mines_text(ses, "Открывай клетки 👇"), reply_markup=_mines_kb(ses))


@router.callback_query(F.data.startswith("mines:"))
async def cb_mines(call: CallbackQuery) -> None:
    parts = call.data.split(":")
    if len(parts) < 3:
        await call.answer()
        return
    sid, action = parts[1], parts[2]
    ses = _mines.get(sid)
    if ses is None or ses.done:
        await call.answer("Эта игра уже закончена")
        return
    if call.from_user.id != ses.user_id:
        await call.answer("Это не твоё поле 🙃", show_alert=True)
        return

    if action == "cash":
        await _mines_cashout(call, ses)
        return

    idx = int(action)
    if idx in ses.opened:
        await call.answer()
        return

    if idx in ses.bombs:
        ses.done = True
        ses.opened.add(idx)
        _mines.pop(ses.sid, None)
        u.clear_busy(ses.user_id)
        balance = await db.get_balance(ses.user_id)
        await db.record_game(ses.user_id, "mines", ses.bet, 0,
                             f"бум на {len(ses.opened)}-й", call.message.chat.id)
        await call.message.edit_text(
            _mines_text(ses, f"💥 <b>БУМ!</b> Мина на {len(ses.opened)}-м открытии.\n"
                             f"{_result_line(ses.bet, 0, balance)}"),
            reply_markup=kb.repeat_kb("mines", ses.bet, str(ses.mines)),
        )
        await call.answer("💥 Мина!")
        return

    ses.opened.add(idx)
    safe_left = 25 - ses.mines - len(ses.opened)
    if safe_left == 0:
        await _mines_cashout(call, ses, perfect=True)
        return
    try:
        await call.message.edit_text(_mines_text(ses, "Открывай дальше или забирай 👇"),
                                     reply_markup=_mines_kb(ses))
    except TelegramBadRequest:
        pass
    await call.answer("💎")


async def _mines_cashout(call: CallbackQuery, ses: MinesSession, perfect: bool = False) -> None:
    ses.done = True
    _mines.pop(ses.sid, None)
    u.clear_busy(ses.user_id)
    mult = gl.mines_multiplier(ses.mines, len(ses.opened))
    payout = int(ses.bet * mult)
    await db.credit(ses.user_id, payout, kind="win", meta="mines")
    balance = await db.get_balance(ses.user_id)
    await db.record_game(ses.user_id, "mines", ses.bet, payout,
                         f"x{mult:.2f} ({len(ses.opened)} клеток)", call.message.chat.id)
    head = ("🏆 <b>ПОЛНОЕ ПОЛЕ!</b> Все безопасные клетки открыты!"
            if perfect else f"💰 <b>Забрал на x{mult:.2f}</b>")
    await call.message.edit_text(
        _mines_text(ses, f"{head}\n{_result_line(ses.bet, payout, balance)}"),
        reply_markup=kb.repeat_kb("mines", ses.bet, str(ses.mines)),
    )
    await call.answer("Забрал 💰")


# ═════════════════════════════ КНОПКА «ЕЩЁ РАЗ» ═════════════════════════════
@router.callback_query(F.data.startswith("again:"))
async def cb_again(call: CallbackQuery, bot: Bot) -> None:
    parts = call.data.split(":")
    game = parts[1]
    bet = parts[2]
    extra = parts[3] if len(parts) > 3 else ""
    uid = call.from_user.id
    name = u.display_name(call.from_user)
    await call.answer()

    fake = call.message  # отвечаем в тот же чат
    if game == "slots":
        await play_slots(fake, uid, name, bet)
    elif game == "roulette":
        await play_roulette(fake, uid, name, bet, extra or "красное")
    elif game == "dice":
        await play_dice(fake, bot, uid, name, bet)
    elif game == "crash":
        await fake.answer(f"🚀 {name}, запусти ракету командой <code>/crash {bet}</code>")
    elif game == "mines":
        await fake.answer(f"💣 {name}, начни командой <code>/mines {bet} {extra or 3}</code>")
