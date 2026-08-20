# -*- coding: utf-8 -*-
"""Соцпомощь, бонусы, работа, переводы."""
from __future__ import annotations

import random

from aiogram import Router
from aiogram.filters import Command, CommandObject
from aiogram.types import Message

import config
import database as db
import utils as u
from utils import money

router = Router(name="economy")

BEG_FLAVOR = [
    "Подошёл к прохожему, состроил грустные глаза",
    "Постоял с табличкой «слил всё в слоты»",
    "Нашёл мелочь под диваном",
    "Продал старый скин",
    "Спел под гитару у метро",
    "Сдал бутылки",
    "Выпросил у бармена в долг",
    "Государство выплатило пособие для лудоманов",
]

WORK_FLAVOR = [
    ("💻", "Пофиксил баг в проде"),
    ("🍕", "Развозил пиццу"),
    ("🧹", "Мыл полы в казино"),
    ("📦", "Разгружал вагоны"),
    ("🎤", "Провёл стрим"),
    ("🚕", "Таксовал ночную смену"),
    ("🧃", "Работал на соковыжималке"),
    ("🐕", "Выгуливал соседского пса"),
]


@router.message(Command("bomj", "beg", "бомж", "попрошайка", "сотка"))
async def cmd_beg(message: Message) -> None:
    uid = message.from_user.id
    async with u.lock(uid):
        balance = await db.get_balance(uid)
        if balance >= config.BEG_THRESHOLD:
            await message.reply(
                f"🙄 У тебя {money(balance)} — не бедствуешь.\n"
                f"Соцпомощь дают только если на балансе меньше {money(config.BEG_THRESHOLD)}."
            )
            return
        left = await db.cooldown_left(uid, "beg")
        if left > 0:
            await message.reply(f"⏳ Слишком часто. Приходи через <b>{u.human_time(left)}</b>.")
            return

        await db.credit(uid, config.BEG_AMOUNT, kind="beg", meta="social")
        await db.bump_beg(uid, config.BEG_AMOUNT)
        await db.set_cooldown(uid, "beg", config.BEG_COOLDOWN)
        new_bal = await db.get_balance(uid)
        row = await db.get_user(uid)

    await message.reply(
        f"🥺 <b>{random.choice(BEG_FLAVOR)}</b>\n\n"
        f"Тебе накинули <b>{money(config.BEG_AMOUNT)}</b>.\n"
        f"Баланс: <b>{money(new_bal)}</b>\n"
        f"<i>Всего попрошайничал {row['beg_count']} раз(а). Следующий раз через "
        f"{u.human_time(config.BEG_COOLDOWN)}.</i>"
    )


@router.message(Command("bonus", "daily", "бонус"))
async def cmd_bonus(message: Message) -> None:
    uid = message.from_user.id
    async with u.lock(uid):
        left = await db.cooldown_left(uid, "bonus")
        if left > 0:
            await message.reply(f"🎁 Бонус уже забран. Следующий через <b>{u.human_time(left)}</b>.")
            return
        row = await db.get_user(uid)
        streak = min(int(row["bonus_streak"]) + 1, config.BONUS_STREAK_MAX)
        amount = config.BONUS_BASE + (streak - 1) * config.BONUS_STREAK_STEP
        await db.credit(uid, amount, kind="bonus", meta=f"streak={streak}")
        await db.set_bonus_streak(uid, streak)
        await db.set_cooldown(uid, "bonus", config.BONUS_COOLDOWN)
        bal = await db.get_balance(uid)

    stars = "🔥" * streak + "▫️" * (config.BONUS_STREAK_MAX - streak)
    await message.reply(
        f"🎁 <b>Ежедневный бонус: +{money(amount)}</b>\n"
        f"Серия: {stars} ({streak}/{config.BONUS_STREAK_MAX})\n"
        f"Баланс: <b>{money(bal)}</b>"
    )


@router.message(Command("work", "работа", "job"))
async def cmd_work(message: Message) -> None:
    uid = message.from_user.id
    async with u.lock(uid):
        left = await db.cooldown_left(uid, "work")
        if left > 0:
            await message.reply(f"😴 Ты устал. Следующая смена через <b>{u.human_time(left)}</b>.")
            return
        emoji, text = random.choice(WORK_FLAVOR)
        amount = random.randint(config.WORK_MIN, config.WORK_MAX)
        crit = random.random() < 0.10
        if crit:
            amount *= 3
        await db.credit(uid, amount, kind="work", meta=text)
        await db.set_cooldown(uid, "work", config.WORK_COOLDOWN)
        bal = await db.get_balance(uid)

    bonus_line = "\n⭐️ <b>Премия! Заработок x3</b>" if crit else ""
    await message.reply(
        f"{emoji} <b>{text}</b>{bonus_line}\n\n"
        f"Заработано: <b>{money(amount)}</b>\nБаланс: <b>{money(bal)}</b>\n"
        f"<i>Следующая смена через {u.human_time(config.WORK_COOLDOWN)}.</i>"
    )


@router.message(Command("pay", "send", "transfer", "перевод", "перевести", "закинуть"))
async def cmd_pay(message: Message, command: CommandObject) -> None:
    """Перевод другому игроку. /pay @ник 500  или ответом на сообщение: /pay 500"""
    sender = message.from_user.id
    args = (command.args or "").split()

    target_id: int | None = None
    amount_raw: str | None = None

    if message.reply_to_message and message.reply_to_message.from_user \
            and not message.reply_to_message.from_user.is_bot:
        ru = message.reply_to_message.from_user
        await db.ensure_user(ru.id, ru.username, ru.first_name)
        target_id = ru.id
        amount_raw = args[0] if args else None
    elif len(args) >= 2:
        who = args[0]
        if who.lstrip("-").isdigit():
            target_id = int(who)
        else:
            row = await db.find_user_by_username(who)
            target_id = int(row["user_id"]) if row else None
        amount_raw = args[1]

    if target_id is None or amount_raw is None:
        await message.reply(
            "💸 Как переводить:\n"
            "<code>/pay @ник 500</code>\n"
            "или ответом на сообщение: <code>/pay 500</code>\n\n"
            "<i>Если ник не находится — игрок ещё не писал боту.</i>"
        )
        return
    if target_id == sender:
        await message.reply("🤨 Сам себе? Так деньги не работают.")
        return

    target = await db.get_user(target_id)
    if target is None:
        await message.reply("Такого игрока нет в базе — пусть напишет боту /start.")
        return

    async with u.lock(sender):
        balance = await db.get_balance(sender)
        try:
            amount = u.parse_amount(amount_raw, balance)
        except u.BetError as e:
            await message.reply(f"❌ {e}")
            return
        if amount < config.TRANSFER_MIN:
            await message.reply(f"Минимальный перевод — {money(config.TRANSFER_MIN)}")
            return
        if amount > balance:
            await message.reply(f"Не хватает. На балансе {money(balance)}")
            return
        fee = amount * config.TRANSFER_FEE_PCT // 100
        received = amount - fee
        if not await db.debit(sender, amount, kind="transfer_out", meta=str(target_id)):
            await message.reply("Не хватает денег.")
            return
        await db.credit(target_id, received, kind="transfer_in", meta=str(sender))

    fee_line = f"\nКомиссия: {money(fee)}" if fee else ""
    await message.reply(
        f"💸 {u.display_name(message.from_user)} → {u.row_mention(target)}\n"
        f"Переведено: <b>{money(received)}</b>{fee_line}"
    )
