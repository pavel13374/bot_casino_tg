# -*- coding: utf-8 -*-
"""Регистрация пользователя в БД перед любым хэндлером + бан-фильтр."""
from __future__ import annotations

from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject, User

import database as db


class UserMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user: User | None = data.get("event_from_user")
        if user is None or user.is_bot:
            return await handler(event, data)

        row = await db.ensure_user(user.id, user.username, user.first_name)
        if row["is_banned"]:
            if isinstance(event, Message):
                await event.reply("🚫 Ты забанен в казино.")
            elif isinstance(event, CallbackQuery):
                await event.answer("🚫 Ты забанен в казино.", show_alert=True)
            return None

        data["db_user"] = row
        return await handler(event, data)
