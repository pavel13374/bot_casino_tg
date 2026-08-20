# -*- coding: utf-8 -*-
"""Админка: выдать/забрать деньги, статистика казино, рассылка, баны."""
from __future__ import annotations

import asyncio

from aiogram import Bot, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import Message

import config
import database as db
import utils as u
from utils import money

router = Router(name="admin")

ADMIN_HELP = f"""🛠 <b>Админ-команды</b>

<code>/give @ник 5000</code> — выдать деньги (или ответом на сообщение: <code>/give 5000</code>)
<code>/take @ник 5000</code> — забрать
<code>/setbal @ник 1000</code> — установить точный баланс

<b>Вместо ника можно писать <code>all</code> — применится ко всем сразу:</b>
<code>/give all 5000</code> · <code>/take all 1000</code> · <code>/setbal all 1000</code>
<code>/gstats</code> — статистика казино целиком
<code>/find @ник</code> — карточка игрока с ID
<code>/ban @ник</code> · <code>/unban @ник</code>
<code>/addadmin @ник</code> · <code>/deladmin @ник</code>
<code>/broadcast текст</code> — рассылка всем в личку
<code>/myid</code> — твой Telegram ID

Валюта: {config.CUR} ({config.CUR_SHORT}) {config.CUR_EMOJI}"""


async def _is_admin(message: Message) -> bool:
    if await db.is_admin(message.from_user.id):
        return True
    await message.reply("🚫 Только для админов.")
    return False


ALL_WORDS = {"all", "все", "всем", "всех", "@all", "everyone", "чат"}
ALL = "ALL"


async def _target(message: Message, args: list[str]) -> tuple[int | str | None, list[str]]:
    """Возвращает (user_id | "ALL", оставшиеся аргументы)."""
    if args and args[0].lower().lstrip("@") in {w.lstrip("@") for w in ALL_WORDS}:
        return ALL, args[1:]
    if message.reply_to_message and message.reply_to_message.from_user \
            and not message.reply_to_message.from_user.is_bot:
        await db.ensure_user(
            message.reply_to_message.from_user.id,
            message.reply_to_message.from_user.username,
            message.reply_to_message.from_user.first_name,
        )
        return message.reply_to_message.from_user.id, args
    if not args:
        return None, args
    who = args[0]
    if who.lstrip("-").isdigit():
        return int(who), args[1:]
    row = await db.find_user_by_username(who)
    return (int(row["user_id"]) if row else None), args[1:]


@router.message(Command("myid", "id", "мойид"))
async def cmd_myid(message: Message) -> None:
    await message.reply(
        f"🆔 Твой Telegram ID: <code>{message.from_user.id}</code>\n"
        f"ID этого чата: <code>{message.chat.id}</code>"
    )


@router.message(Command("claimadmin"))
async def cmd_claimadmin(message: Message, command: CommandObject) -> None:
    code = (command.args or "").strip()
    if not config.ADMIN_SETUP_CODE:
        await message.reply("Секретный код не задан в .env (ADMIN_SETUP_CODE).")
        return
    if code != config.ADMIN_SETUP_CODE:
        await message.reply("❌ Неверный код.")
        return
    await db.set_admin(message.from_user.id, True)
    await message.reply(
        f"👑 Готово, ты админ. Твой ID: <code>{message.from_user.id}</code>\n"
        f"Впиши его в <code>ADMIN_IDS</code> в .env, чтобы права не потерялись.\n"
        f"Команды: /admin"
    )


@router.message(Command("admin", "админ", "adminhelp"))
async def cmd_admin(message: Message) -> None:
    if not await _is_admin(message):
        return
    await message.answer(ADMIN_HELP)


@router.message(Command("give", "выдать", "начислить"))
async def cmd_give(message: Message, command: CommandObject) -> None:
    if not await _is_admin(message):
        return
    args = (command.args or "").split()
    target, rest = await _target(message, args)
    if target is None or not rest:
        await message.reply("Как: <code>/give @ник 5000</code>\n"
                            "Всем сразу: <code>/give all 5000</code>\n"
                            "Или ответом на сообщение: <code>/give 5000</code>\n"
                            "<i>Если ник не находится — игрок ещё не писал боту.</i>")
        return
    try:
        amount = u.parse_amount(rest[0], 0, allow_all=False)
    except u.BetError as e:
        await message.reply(f"❌ {e}")
        return
    if amount <= 0:
        await message.reply("Сумма должна быть больше нуля.")
        return

    if target == ALL:
        ids = await db.all_user_ids()
        for uid in ids:
            await db.credit(uid, amount, kind="admin_give", meta=str(message.from_user.id))
            await db.add_gifted(uid, amount)
        await message.reply(f"🎉 Всем ({len(ids)}) начислено по <b>{money(amount)}</b>")
        return

    if await db.get_user(target) is None:
        await message.reply("Игрок не найден в базе — пусть напишет боту /start.")
        return
    bal = await db.credit(target, amount, kind="admin_give", meta=str(message.from_user.id))
    await db.add_gifted(target, amount)
    row = await db.get_user(target)
    await message.reply(
        f"💵 Выдано <b>{money(amount)}</b> игроку {u.row_mention(row)}\n"
        f"Новый баланс: <b>{money(bal)}</b>"
    )
    try:
        await message.bot.send_message(
            target, f"🎁 Админ начислил тебе <b>{money(amount)}</b>!\nБаланс: <b>{money(bal)}</b>"
        )
    except Exception:
        pass


@router.message(Command("take", "забрать", "снять"))
async def cmd_take(message: Message, command: CommandObject) -> None:
    if not await _is_admin(message):
        return
    args = (command.args or "").split()
    target, rest = await _target(message, args)
    if target is None or not rest:
        await message.reply("Как: <code>/take @ник 5000</code>\n"
                            "Со всех сразу: <code>/take all 5000</code>")
        return

    if target == ALL:
        ids = await db.all_user_ids()
        taken = 0
        for uid in ids:
            bal = await db.get_balance(uid)
            try:
                amount = min(u.parse_amount(rest[0], bal), bal)
            except u.BetError as e:
                await message.reply(f"❌ {e}")
                return
            if amount > 0:
                await db.credit(uid, -amount, kind="admin_take", meta=str(message.from_user.id))
                taken += amount
        await message.reply(f"💸 Снято со всех ({len(ids)}) суммарно <b>{money(taken)}</b>")
        return

    row = await db.get_user(target)
    if row is None:
        await message.reply("Игрок не найден.")
        return
    try:
        amount = u.parse_amount(rest[0], int(row["balance"]))
    except u.BetError as e:
        await message.reply(f"❌ {e}")
        return
    amount = min(amount, int(row["balance"]))
    bal = await db.credit(target, -amount, kind="admin_take", meta=str(message.from_user.id))
    await message.reply(f"💸 Забрано <b>{money(amount)}</b> у {u.row_mention(row)}\n"
                        f"Новый баланс: <b>{money(bal)}</b>")


@router.message(Command("setbal", "setbalance", "баланс_установить"))
async def cmd_setbal(message: Message, command: CommandObject) -> None:
    if not await _is_admin(message):
        return
    args = (command.args or "").split()
    target, rest = await _target(message, args)
    if target is None or not rest:
        await message.reply("Как: <code>/setbal @ник 1000</code>\n"
                            "Всем сразу: <code>/setbal all 1000</code>")
        return
    try:
        amount = max(0, u.parse_amount(rest[0], 0, allow_all=False))
    except u.BetError as e:
        await message.reply(f"❌ {e}")
        return

    if target == ALL:
        ids = await db.all_user_ids()
        for uid in ids:
            await db.set_balance(uid, amount, meta=str(message.from_user.id))
        await message.reply(
            f"⚙️ Всем ({len(ids)}) установлен баланс <b>{money(amount)}</b>\n"
            f"<i>Экономика перезапущена, погнали заново.</i>"
        )
        return

    if await db.get_user(target) is None:
        await message.reply("Игрок не найден в базе — пусть напишет боту /start.")
        return
    await db.set_balance(target, amount, meta=str(message.from_user.id))
    row = await db.get_user(target)
    await message.reply(f"⚙️ Баланс {u.row_mention(row)} установлен: <b>{money(amount)}</b>")


@router.message(Command("giveall", "всем"))
async def cmd_giveall(message: Message, command: CommandObject) -> None:
    if not await _is_admin(message):
        return
    try:
        amount = u.parse_amount((command.args or "").strip(), 0, allow_all=False)
    except u.BetError as e:
        await message.reply(f"❌ {e}")
        return
    if amount <= 0:
        await message.reply("Сумма должна быть больше нуля.")
        return
    ids = await db.all_user_ids()
    for uid in ids:
        await db.credit(uid, amount, kind="admin_giveall", meta=str(message.from_user.id))
        await db.add_gifted(uid, amount)
    await message.reply(f"🎉 Всем ({len(ids)}) начислено по <b>{money(amount)}</b>")


@router.message(Command("find", "инфо", "userinfo"))
async def cmd_find(message: Message, command: CommandObject) -> None:
    if not await _is_admin(message):
        return
    target, _ = await _target(message, (command.args or "").split())
    if target == ALL:
        await message.reply("Тут <code>all</code> не работает — только конкретный игрок.")
        return
    if target is None:
        await message.reply("Как: <code>/find @ник</code>")
        return
    row = await db.get_user(target)
    if row is None:
        await message.reply("Игрок не найден.")
        return
    await message.reply(
        f"👤 {u.row_mention(row)}\n"
        f"ID: <code>{row['user_id']}</code>\n"
        f"Ник: @{row['username'] or '—'}\n"
        f"Баланс: <b>{money(row['balance'])}</b>\n"
        f"Игр: {row['games_played']} · побед: {row['games_won']}\n"
        f"Оборот: {money(row['total_wagered'])}\n"
        f"Выиграл: {money(row['total_won'])} · слил: {money(row['total_lost'])}\n"
        f"Получено от админов: {money(row['gifted_in'])}\n"
        f"Админ: {'да' if row['is_admin'] else 'нет'} · "
        f"бан: {'да' if row['is_banned'] else 'нет'}"
    )


@router.message(Command("gstats", "casino", "казино"))
async def cmd_gstats(message: Message) -> None:
    if not await _is_admin(message):
        return
    s = await db.global_stats()
    rtp = (s["payout"] / s["bet"] * 100) if s["bet"] else 0
    games = "\n".join(f"   {g} — {c}" for g, c in s["top_games"]) or "   —"
    await message.reply(
        f"🏛 <b>Статистика казино</b>\n\n"
        f"👥 Игроков: <b>{s['users']}</b>\n"
        f"💰 Денег на руках: <b>{money(s['money'])}</b>\n"
        f"🎮 Сыграно игр: <b>{s['games']}</b>\n"
        f"🎰 Оборот ставок: <b>{money(s['wagered'])}</b>\n"
        f"📤 Выплачено: <b>{money(s['payout'])}</b>\n"
        f"📊 Фактический RTP: <b>{rtp:.2f}%</b>\n"
        f"🏦 Профит казино: <b>{money(s['bet'] - s['payout'])}</b>\n"
        f"🥺 Роздано попрошайкам: <b>{money(s['begged'])}</b>\n\n"
        f"🔥 Популярные игры:\n{games}"
    )


@router.message(Command("ban"))
async def cmd_ban(message: Message, command: CommandObject) -> None:
    if not await _is_admin(message):
        return
    target, _ = await _target(message, (command.args or "").split())
    if target == ALL:
        await message.reply("Тут <code>all</code> не работает — только конкретный игрок.")
        return
    if target is None:
        await message.reply("Как: <code>/ban @ник</code>")
        return
    await db.set_banned(target, True)
    await message.reply(f"🚫 Игрок <code>{target}</code> забанен.")


@router.message(Command("unban"))
async def cmd_unban(message: Message, command: CommandObject) -> None:
    if not await _is_admin(message):
        return
    target, _ = await _target(message, (command.args or "").split())
    if target == ALL:
        await message.reply("Тут <code>all</code> не работает — только конкретный игрок.")
        return
    if target is None:
        await message.reply("Как: <code>/unban @ник</code>")
        return
    await db.set_banned(target, False)
    await message.reply(f"✅ Игрок <code>{target}</code> разбанен.")


@router.message(Command("addadmin"))
async def cmd_addadmin(message: Message, command: CommandObject) -> None:
    if not await _is_admin(message):
        return
    target, _ = await _target(message, (command.args or "").split())
    if target == ALL:
        await message.reply("Тут <code>all</code> не работает — только конкретный игрок.")
        return
    if target is None:
        await message.reply("Как: <code>/addadmin @ник</code>")
        return
    await db.set_admin(target, True)
    await message.reply(f"👑 Игрок <code>{target}</code> теперь админ.")


@router.message(Command("deladmin"))
async def cmd_deladmin(message: Message, command: CommandObject) -> None:
    if not await _is_admin(message):
        return
    target, _ = await _target(message, (command.args or "").split())
    if target == ALL:
        await message.reply("Тут <code>all</code> не работает — только конкретный игрок.")
        return
    if target is None:
        await message.reply("Как: <code>/deladmin @ник</code>")
        return
    if target in config.ADMIN_IDS:
        await message.reply("Этот админ прописан в .env — убери его оттуда.")
        return
    await db.set_admin(target, False)
    await message.reply(f"Права сняты с <code>{target}</code>.")


@router.message(Command("broadcast", "рассылка"))
async def cmd_broadcast(message: Message, command: CommandObject, bot: Bot) -> None:
    if not await _is_admin(message):
        return
    text = (command.args or "").strip()
    if not text:
        await message.reply("Как: <code>/broadcast Сегодня раздача!</code>")
        return
    ids = await db.all_user_ids()
    ok = fail = 0
    for uid in ids:
        try:
            await bot.send_message(uid, f"📢 <b>Объявление</b>\n\n{text}")
            ok += 1
        except Exception:
            fail += 1
        await asyncio.sleep(0.05)
    await message.reply(f"📢 Разослано: {ok}, не доставлено: {fail}")
