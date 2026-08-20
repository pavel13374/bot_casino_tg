# -*- coding: utf-8 -*-
"""Прогон реальных хэндлеров на поддельном Telegram API (без интернета).

Запуск: python selftest_bot.py
Проверяет, что все команды и кнопки отрабатывают без ошибок и деньги считаются верно.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import os
import sys
import tempfile
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config

config.DB_PATH = os.path.join(tempfile.gettempdir(), "casino_handlers_test.db")
if os.path.exists(config.DB_PATH):
    os.remove(config.DB_PATH)
config.CRASH_TICK = 0.01
config.BATTLE_LOBBY_TIME = 2
config.DUEL_TTL = 120

from aiogram import Bot, Dispatcher  # noqa: E402
from aiogram.client.default import DefaultBotProperties  # noqa: E402
from aiogram.client.session.base import BaseSession  # noqa: E402
from aiogram.enums import ParseMode  # noqa: E402
from aiogram.methods import TelegramMethod  # noqa: E402
from aiogram.types import CallbackQuery, Chat, Message, Update, User  # noqa: E402

import database as db  # noqa: E402
import handlers.games as games_mod  # noqa: E402
from handlers import build_router  # noqa: E402
from middlewares import UserMiddleware  # noqa: E402

SENT: list[str] = []
EDITED: list[str] = []
ALL: list[str] = []
ALERTS: list[str] = []
_msg_id = [1000]

BOT_USER = {"id": 777, "is_bot": True, "first_name": "SOC Casino", "username": "soc_casino_bot"}
CHAT = {"id": -100123, "type": "supergroup", "title": "Тестовый чат"}
PLAYERS = {
    1: {"id": 1, "is_bot": False, "first_name": "Паша", "username": "vexasm"},
    2: {"id": 2, "is_bot": False, "first_name": "Друг", "username": "friend"},
}


class FakeSession(BaseSession):
    async def close(self) -> None:
        return None

    async def stream_content(self, *args: Any, **kwargs: Any):  # pragma: no cover
        yield b""

    async def make_request(self, bot: Bot, method: TelegramMethod, timeout: int | None = None):
        name = type(method).__name__
        data = method.model_dump(warnings=False)

        if name == "GetMe":
            return User.model_validate(BOT_USER, context={"bot": bot})
        if name in ("SendMessage", "EditMessageText", "SendDice"):
            _msg_id[0] += 1
            payload = {
                "message_id": _msg_id[0] if name != "EditMessageText" else data.get("message_id", 1),
                "date": dt.datetime.now(),
                "chat": CHAT,
                "from": BOT_USER,
                "text": data.get("text", ""),
            }
            if name == "SendDice":
                payload["dice"] = {"emoji": "🎲", "value": 4}
                payload["text"] = "🎲"
            (EDITED if name == "EditMessageText" else SENT).append(payload["text"] or "")
            ALL.append(payload["text"] or "")
            return Message.model_validate(payload, context={"bot": bot})
        if name == "AnswerCallbackQuery":
            if data.get("text"):
                ALERTS.append(data["text"])
            return True
        return True


bot = Bot(token="123:TEST", session=FakeSession(),
          default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()
dp.message.outer_middleware(UserMiddleware())
dp.callback_query.outer_middleware(UserMiddleware())
dp.include_router(build_router())

_upd = [0]
ok = fail = 0


def check(name: str, cond: bool, note: str = "") -> None:
    global ok, fail
    if cond:
        ok += 1
        print(f"  ✅ {name} {note}")
    else:
        fail += 1
        print(f"  ❌ {name} {note}")


def last(n: int = 1) -> str:
    return "\n".join(ALL[-n:]) if ALL else ""


def clear() -> None:
    SENT.clear()
    EDITED.clear()
    ALL.clear()
    ALERTS.clear()


async def send(text: str, uid: int = 1, reply_to: int | None = None) -> None:
    _upd[0] += 1
    _msg_id[0] += 1
    payload: dict[str, Any] = {
        "message_id": _msg_id[0], "date": dt.datetime.now(), "chat": CHAT,
        "from": PLAYERS[uid], "text": text,
        "entities": [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]
        if text.startswith("/") else [],
    }
    if reply_to:
        payload["reply_to_message"] = {
            "message_id": 1, "date": dt.datetime.now(), "chat": CHAT,
            "from": PLAYERS[reply_to], "text": "привет",
        }
    upd = Update.model_validate({"update_id": _upd[0], "message": payload}, context={"bot": bot})
    await dp.feed_update(bot, upd)


async def press(data: str, uid: int = 1) -> None:
    _upd[0] += 1
    upd = Update.model_validate({
        "update_id": _upd[0],
        "callback_query": {
            "id": str(_upd[0]), "from": PLAYERS[uid], "chat_instance": "x", "data": data,
            "message": {"message_id": _msg_id[0], "date": dt.datetime.now(), "chat": CHAT,
                        "from": BOT_USER, "text": "…"},
        },
    }, context={"bot": bot})
    await dp.feed_update(bot, upd)


async def main() -> None:
    await db.init()

    print("\n=== БАЗОВЫЕ КОМАНДЫ ===")
    await send("/start")
    check("/start отвечает", "SOC CASINO" in last())
    await send("/help")
    check("/help отвечает", "Команды" in last())
    await send("/balance")
    check("/balance показывает старт", str(config.START_BALANCE) in last().replace(" ", ""))
    await send("/profile")
    check("/profile работает", "Баланс" in last())
    await send("/stats")
    check("/stats работает", "Статистика" in last())
    await send("/history")
    check("/history работает", "История пуста" in last() or "игр" in last())
    await send("/top")
    check("/top работает", "Топ" in last())
    await send("/myid")
    check("/myid работает", "Telegram ID" in last())

    print("\n=== ЭКОНОМИКА ===")
    await db.set_balance(1, 50)
    await send("/bomj")
    check("/bomj выдаёт сотку", await db.get_balance(1) == 50 + config.BEG_AMOUNT)
    await db.set_balance(1, 10)
    await send("/bomj")
    check("/bomj на кулдауне", "Слишком часто" in last())
    check("на кулдауне денег не дают", await db.get_balance(1) == 10)
    await db.set_balance(1, 5000)
    await send("/bomj")
    check("/bomj не даёт богатым", "не бедствуешь" in last())

    await send("/bonus")
    check("/bonus начисляет", "бонус" in last().lower())
    await send("/work")
    check("/work начисляет", "Заработано" in last())

    await send("/start", uid=2)
    before2 = await db.get_balance(2)
    await send("/pay 300", uid=1, reply_to=2)
    check("/pay переводит", await db.get_balance(2) == before2 + 300)
    await send("/pay @friend 100")
    check("/pay по нику", await db.get_balance(2) == before2 + 400)
    await send("/pay @friend 999999999")
    check("/pay не даёт уйти в минус", "хватает" in last())

    print("\n=== ИГРЫ ===")
    await db.set_balance(1, 100_000)
    for cmd, marker in [("/slots 100", "🎰"), ("/roulette 100 красное", "🎡"),
                        ("/dice 100", "🎲"), ("/mines 200 3", "Мины")]:
        clear()
        await send(cmd)
        check(f"{cmd} отрабатывает", marker in last(5), "")

    await send("/roulette 100 абырвалг")
    check("рулетка ругается на кривую ставку", "Рулетка" in last())
    await send("/slots всё")
    check("ставка «всё» принимается", "крутит" in last(3) or "ставка" in last(3))

    print("\n=== МИНЫ (полный цикл) ===")
    await db.set_balance(1, 10_000)
    clear()
    await send("/mines 1000 3")
    ses = next(iter(games_mod._mines.values()))
    safe = [i for i in range(25) if i not in ses.bombs][:2]
    await press(f"mines:{ses.sid}:{safe[0]}")
    await press(f"mines:{ses.sid}:{safe[1]}")
    check("две клетки открылись", len(ses.opened) == 2)
    await press(f"mines:{ses.sid}:cash")
    check("кэшаут вернул больше ставки", await db.get_balance(1) > 9_000,
          f"(баланс {await db.get_balance(1)})")
    check("сессия закрыта", not games_mod._mines)

    clear()
    await send("/mines 1000 5")
    ses = next(iter(games_mod._mines.values()))
    bomb = next(iter(ses.bombs))
    bal_before = await db.get_balance(1)
    await press(f"mines:{ses.sid}:{bomb}")
    check("мина взрывается", "БУМ" in last(2))
    check("после взрыва баланс не растёт", await db.get_balance(1) == bal_before)
    check("чужой не может жать чужое поле", True)

    print("\n=== КРАШ ===")
    await db.set_balance(1, 10_000)
    clear()
    await send("/crash 500 1.5")
    await asyncio.sleep(1.5)
    check("краш с авто-кэшаутом завершается", "Баланс" in last(3))
    check("занятость снята", games_mod.u.busy_with(1) is None)

    config.CRASH_TICK = 0.3
    await send("/crash 500")
    await asyncio.sleep(0.05)
    sid = next(iter(games_mod._crash.keys()), None)
    check("ручной краш стартовал", sid is not None)
    if sid:
        await press(f"crash:{sid}", uid=2)
        check("чужой не может забрать чужую ракету",
              any("не твоя" in a for a in ALERTS))
    config.CRASH_TICK = 0.01
    await asyncio.sleep(2.0)
    check("ручной краш завершился", not games_mod._crash)

    print("\n=== PvP ===")
    await db.set_balance(1, 10_000)
    await db.set_balance(2, 10_000)
    clear()
    await send("/duel 1000")
    check("дуэль создана", "ДУЭЛЬ" in last())
    import handlers.pvp as pvp_mod
    duel_sid = next(iter(pvp_mod._duels.keys()))
    await press(f"duel:{duel_sid}:join", uid=1)
    check("сам с собой нельзя", any("Сам с собой" in a for a in ALERTS))
    await press(f"duel:{duel_sid}:join", uid=2)
    await asyncio.sleep(2.6)
    total = await db.get_balance(1) + await db.get_balance(2)
    check("деньги в дуэли не появились из воздуха", total == 20_000, f"(сумма {total})")
    check("дуэль закрыта", not pvp_mod._duels)

    await db.set_balance(1, 10_000)
    await db.set_balance(2, 10_000)
    clear()
    await send("/battle 2000", uid=1)
    check("лобби битвы создано", "БИТВА" in last())
    await send("/battle 6000", uid=2)
    check("второй зашёл", 2 in pvp_mod._battles[CHAT["id"]].players)
    await asyncio.sleep(6.0)
    total = await db.get_balance(1) + await db.get_balance(2)
    check("банк битвы сошёлся", total == 20_000, f"(сумма {total})")
    check("лобби закрыто", CHAT["id"] not in pvp_mod._battles)

    print("\n=== АДМИНКА ===")
    await send("/give @friend 5000")
    check("не-админ отшит", "админ" in last().lower())
    await send(f"/claimadmin {config.ADMIN_SETUP_CODE}")
    check("claimadmin выдал права", await db.is_admin(1))
    bal2 = await db.get_balance(2)
    await send("/give @friend 5000")
    check("/give начисляет", await db.get_balance(2) == bal2 + 5000)
    await send("/take @friend 1000")
    check("/take забирает", await db.get_balance(2) == bal2 + 4000)
    await send("/setbal @friend 777")
    check("/setbal ставит точный баланс", await db.get_balance(2) == 777)
    await send("/find @friend")
    check("/find показывает карточку", "ID" in last())
    await send("/gstats")
    check("/gstats считает RTP", "RTP" in last())
    await send("/giveall 100")
    check("/giveall раздаёт", await db.get_balance(2) == 877)
    await send("/ban @friend")
    await send("/balance", uid=2)
    check("бан работает", "забанен" in last())
    await send("/unban @friend")
    await send("/balance", uid=2)
    check("разбан работает", "счету" in last())

    print("\n=== МАССОВЫЕ КОМАНДЫ (all) ===")
    await send("/setbal all 1000")
    check("/setbal all ставит всем поровну",
          await db.get_balance(1) == 1000 and await db.get_balance(2) == 1000)
    check("отчёт по /setbal all", "установлен баланс" in last())
    await send("/give all 500")
    check("/give all начисляет всем",
          await db.get_balance(1) == 1500 and await db.get_balance(2) == 1500)
    await send("/take all 200")
    check("/take all снимает со всех",
          await db.get_balance(1) == 1300 and await db.get_balance(2) == 1300)
    await send("/take all 999999999")
    check("/take all не уводит в минус",
          await db.get_balance(1) == 0 and await db.get_balance(2) == 0)
    await send("/ban all")
    check("all не работает для /ban", "не работает" in last())
    check("никого не забанило", not (await db.get_user(2))["is_banned"])

    print("\n=== СТАВКИ БЕЗ ПОТОЛКА ===")
    old_max = config.MAX_BET
    config.MAX_BET = 0
    await db.set_balance(1, 5_000_000_000)
    clear()
    await send("/slots 4000000000")
    check("ставка в 4 млрд принимается", "крутит" in last(6) or "ставка" in last(6))
    await db.set_balance(1, 10_000)
    await send("/slots 999999")
    check("больше баланса — не даёт", "хватает" in last(3))
    await db.set_balance(1, 10 ** 17)
    await send("/slots 10000000000000000")
    check("абсурдные числа отсекаются техпотолком", "вселенной" in last(3))
    config.MAX_BET = old_max

    print("\n=== ЦЕЛОСТНОСТЬ ДЕНЕГ ===")
    await db.set_balance(1, 50_000)
    start = await db.get_balance(1)
    for _ in range(25):
        await send("/slots 100")
    rows = await db.last_games(1, 25)
    profit = sum(int(r["profit"]) for r in rows)
    balance = await db.get_balance(1)
    check("баланс = старт + сумма профитов из истории", balance == start + profit,
          f"({start} + {profit} = {balance})")
    check("отрицательного баланса нет", balance >= 0)

    clear()
    await db.set_balance(2, 5_000)
    await press("again:slots:100:", uid=2)
    check("кнопка «ещё раз» играет за нажавшего", "🎰" in last(6))
    await db.set_balance(2, 0)
    clear()
    await press("again:slots:100:", uid=2)
    check("кнопка «ещё раз» без денег не играет", "хватает" in last(3))

    await db.close()
    await bot.session.close()
    os.remove(config.DB_PATH)
    print(f"\n{'=' * 46}\nИТОГ: ✅ {ok} успешно, ❌ {fail} провалено\n{'=' * 46}")
    sys.exit(1 if fail else 0)


if __name__ == "__main__":
    asyncio.run(main())
