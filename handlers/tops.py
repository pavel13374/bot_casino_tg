# -*- coding: utf-8 -*-
"""Топы игроков."""
from __future__ import annotations

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

import database as db
import gamelogic as gl
import keyboards as kb
import utils as u
from utils import money

router = Router(name="tops")

MEDALS = ["🥇", "🥈", "🥉"]
COUNT_KEYS = {"games", "beg"}

ALIASES = {
    "деньги": "balance", "богачи": "balance", "money": "balance", "bal": "balance",
    "профит": "profit", "profit": "profit",
    "слив": "loss", "лохи": "loss", "loss": "loss",
    "оборот": "wagered", "wagered": "wagered",
    "куш": "bigwin", "win": "bigwin", "bigwin": "bigwin",
    "боль": "bigloss", "bigloss": "bigloss",
    "игры": "games", "games": "games",
    "бомжи": "beg", "попрошайки": "beg", "beg": "beg",
}


async def render_top(key: str, limit: int = 10) -> tuple[str, InlineKeyboardMarkup]:
    title = db.TOP_QUERIES.get(key, db.TOP_QUERIES["balance"])[0]
    rows = await db.get_top(key, limit)
    lines = [f"<b>{title}</b>\n"]
    if not rows:
        lines.append("Пока пусто. Сыграйте хоть во что-нибудь 🙂")
    for i, r in enumerate(rows):
        medal = MEDALS[i] if i < 3 else f"<b>{i + 1}.</b>"
        val = int(r["val"])
        if key in COUNT_KEYS:
            value = f"{val}" + (" игр" if key == "games" else " раз")
        else:
            value = money(val)
        extra = ""
        if key == "balance":
            extra = f"  <i>{gl.rank_for(val)}</i>"
        lines.append(f"{medal} {u.row_mention(r)} — <b>{value}</b>{extra}")
    return "\n".join(lines), kb.tops_menu(key)


@router.message(Command("top", "топ", "leaders", "лидеры"))
async def cmd_top(message: Message, command: CommandObject) -> None:
    arg = (command.args or "").strip().lower()
    key = ALIASES.get(arg, arg if arg in db.TOP_QUERIES else "balance")
    text, markup = await render_top(key)
    await message.reply(text, reply_markup=markup)


@router.callback_query(F.data.startswith("top:"))
async def cb_top(call: CallbackQuery) -> None:
    key = call.data.split(":", 1)[1]
    text, markup = await render_top(key)
    try:
        await call.message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest:
        pass
    await call.answer()
