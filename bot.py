# -*- coding: utf-8 -*-
"""SOC CASINO — телеграм-казино на внутренней валюте. Точка входа."""
from __future__ import annotations

import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.types import BotCommand, BotCommandScopeAllGroupChats, BotCommandScopeDefault

import config
import database as db
from handlers import build_router
from middlewares import UserMiddleware

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("casino")

NETWORK_HELP = """
╔══════════════════════════════════════════════════════════════════╗
   НЕ УДАЛОСЬ ПОДКЛЮЧИТЬСЯ К TELEGRAM (api.telegram.org)

   С кодом всё в порядке — это сеть. Что делать:

   1) Включи VPN и запусти бота заново. Самый простой вариант:
      у многих провайдеров api.telegram.org режется напрямую.

   2) Или пропиши прокси в файле .env (строка PROXY=), например:
         PROXY=socks5://127.0.0.1:1080
         PROXY=socks5://логин:пароль@1.2.3.4:1080
         PROXY=http://логин:пароль@1.2.3.4:8080
      Если у тебя на компе уже крутится VPN-клиент с локальным
      SOCKS5 (обычно порт 1080, 10808 или 2080) — просто укажи его.

   3) Проверить руками: открой в браузере
      https://api.telegram.org/bot<ТВОЙ_ТОКЕН>/getMe
      Если браузер тоже не открывает — дело точно в сети, не в боте.

   4) Иногда помогает Wi-Fi с телефона (мобильный интернет) вместо
      домашнего провайдера.
╚══════════════════════════════════════════════════════════════════╝
"""

COMMANDS = [
    BotCommand(command="start", description="🧃 Начать"),
    BotCommand(command="balance", description="💰 Баланс"),
    BotCommand(command="slots", description="🎰 Слоты"),
    BotCommand(command="roulette", description="🎡 Рулетка"),
    BotCommand(command="dice", description="🎲 Кости"),
    BotCommand(command="crash", description="🚀 Краш"),
    BotCommand(command="mines", description="💣 Мины"),
    BotCommand(command="duel", description="🪙 Дуэль 1 на 1"),
    BotCommand(command="battle", description="⚔️ Битва ставок"),
    BotCommand(command="bomj", description="🥺 Попросить денег"),
    BotCommand(command="bonus", description="🎁 Ежедневный бонус"),
    BotCommand(command="work", description="💼 Подработка"),
    BotCommand(command="pay", description="💸 Перевести деньги"),
    BotCommand(command="profile", description="👤 Профиль"),
    BotCommand(command="stats", description="📊 Статистика"),
    BotCommand(command="top", description="🏆 Топы"),
    BotCommand(command="help", description="📖 Все команды"),
]


def build_session() -> AiohttpSession:
    """Обычная сессия, либо через HTTP/SOCKS-прокси из .env"""
    proxy = config.PROXY
    if not proxy:
        return AiohttpSession()

    if proxy.lower().startswith(("socks4://", "socks5://", "socks5h://")):
        try:
            from aiohttp_socks import ProxyConnector
        except ImportError:
            log.error("Для SOCKS-прокси нужен пакет aiohttp-socks. "
                      "Установи его: .venv\\Scripts\\python.exe -m pip install aiohttp-socks")
            sys.exit(1)
        session = AiohttpSession()
        session._connector_type = lambda **kw: ProxyConnector.from_url(proxy, **kw)  # noqa: SLF001
        log.info("Подключаюсь через SOCKS-прокси %s", proxy.split("@")[-1])
        return session

    log.info("Подключаюсь через HTTP-прокси %s", proxy.split("@")[-1])
    return AiohttpSession(proxy=proxy)


async def connect(bot: Bot):
    """Пробуем достучаться до Telegram несколько раз, а не падаем с первой попытки."""
    attempts = max(1, config.CONNECT_RETRIES)
    for i in range(1, attempts + 1):
        try:
            return await bot.get_me()
        except Exception as e:  # noqa: BLE001
            log.warning("Telegram не отвечает (попытка %s из %s): %s",
                        i, attempts, type(e).__name__)
            if i < attempts:
                await asyncio.sleep(5)
    print(NETWORK_HELP)
    return None


async def main() -> None:
    if not config.BOT_TOKEN:
        log.error("Не задан BOT_TOKEN. Впиши токен в файл .env рядом с bot.py")
        sys.exit(1)

    await db.init()
    log.info("База готова: %s", config.DB_PATH)

    bot = Bot(
        token=config.BOT_TOKEN,
        session=build_session(),
        default=DefaultBotProperties(parse_mode=ParseMode.HTML, link_preview_is_disabled=True),
    )
    dp = Dispatcher()
    dp.message.outer_middleware(UserMiddleware())
    dp.callback_query.outer_middleware(UserMiddleware())
    dp.include_router(build_router())

    try:
        me = await connect(bot)
        if me is None:
            return
        log.info("Запущен как @%s (id=%s) — бот в эфире", me.username, me.id)

        try:
            await bot.set_my_commands(COMMANDS, scope=BotCommandScopeDefault())
            await bot.set_my_commands(COMMANDS, scope=BotCommandScopeAllGroupChats())
        except Exception as e:  # noqa: BLE001
            log.warning("Не удалось выставить меню команд: %s", e)

        await bot.delete_webhook(drop_pending_updates=True)
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        log.info("Остановлено")
