# -*- coding: utf-8 -*-
from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder


def main_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="🎰 Слоты", callback_data="menu:slots")
    kb.button(text="🎡 Рулетка", callback_data="menu:roulette")
    kb.button(text="🎲 Кости", callback_data="menu:dice")
    kb.button(text="🚀 Краш", callback_data="menu:crash")
    kb.button(text="💣 Мины", callback_data="menu:mines")
    kb.button(text="⚔️ PvP", callback_data="menu:pvp")
    kb.button(text="👤 Профиль", callback_data="menu:profile")
    kb.button(text="🏆 Топы", callback_data="menu:top")
    kb.button(text="📖 Все команды", callback_data="menu:help")
    kb.adjust(2, 2, 2, 2, 1)
    return kb.as_markup()


def tops_menu(active: str = "balance") -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    order = ["balance", "profit", "loss", "wagered", "bigwin", "bigloss", "games", "beg"]
    titles = {
        "balance": "💰 Богачи", "profit": "📈 Профит", "loss": "💀 Слив",
        "wagered": "🎰 Оборот", "bigwin": "🍀 Куш", "bigloss": "🔥 Боль",
        "games": "🎮 Игры", "beg": "🥺 Попрошайки",
    }
    for key in order:
        mark = "• " if key == active else ""
        kb.button(text=mark + titles[key], callback_data=f"top:{key}")
    kb.button(text="⬅️ Назад в меню", callback_data="menu:back")
    kb.adjust(2, 2, 2, 2, 1)
    return kb.as_markup()


def repeat_kb(game: str, bet: int, extra: str = "") -> InlineKeyboardMarkup:
    """Кнопки «сыграть ещё» — работают для любого, кто нажмёт (за свои деньги)."""
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🔁 Ещё раз", callback_data=f"again:{game}:{bet}:{extra}"),
        InlineKeyboardButton(text="✖️2 ставка", callback_data=f"again:{game}:{bet * 2}:{extra}"),
    ]])
