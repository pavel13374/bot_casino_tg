# -*- coding: utf-8 -*-
"""Конфигурация SOC Casino Bot. Все значения читаются из .env"""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _int(name: str, default: int) -> int:
    try:
        return int(str(os.getenv(name, default)).strip())
    except (TypeError, ValueError):
        return default


def _ids(name: str) -> set[int]:
    raw = os.getenv(name, "") or ""
    out = set()
    for part in raw.replace(";", ",").split(","):
        part = part.strip()
        if part.lstrip("-").isdigit():
            out.add(int(part))
    return out


# ── Основное ────────────────────────────────────────────────────────────────
BOT_TOKEN: str = (os.getenv("BOT_TOKEN") or "").strip()
DB_PATH: str = str(BASE_DIR / (os.getenv("DB_NAME", "casino.db")))

# Прокси для доступа к api.telegram.org, если провайдер его режет.
# Примеры: socks5://127.0.0.1:1080  ·  socks5://user:pass@1.2.3.4:1080
#          http://user:pass@1.2.3.4:8080
PROXY: str = (os.getenv("PROXY") or "").strip()
CONNECT_RETRIES: int = int(os.getenv("CONNECT_RETRIES", "10"))

# Админы: список Telegram ID через запятую. Можно оставить пустым и получить
# права один раз командой /claimadmin <ADMIN_SETUP_CODE>
ADMIN_IDS: set[int] = _ids("ADMIN_IDS")
ADMIN_SETUP_CODE: str = (os.getenv("ADMIN_SETUP_CODE") or "").strip()

# ── Валюта ──────────────────────────────────────────────────────────────────
CUR = os.getenv("CURRENCY_NAME", "СОКи")          # именительный, мн.ч.
CUR_SHORT = os.getenv("CURRENCY_SHORT", "SOC")     # тикер
CUR_EMOJI = os.getenv("CURRENCY_EMOJI", "🧃")      # emoji валюты

# ── Экономика ───────────────────────────────────────────────────────────────
START_BALANCE = _int("START_BALANCE", 1000)

BEG_AMOUNT = _int("BEG_AMOUNT", 100)          # «попрошайка»
BEG_THRESHOLD = _int("BEG_THRESHOLD", 100)    # доступно только если баланс < этого
BEG_COOLDOWN = _int("BEG_COOLDOWN", 60 * 60)  # сек

BONUS_BASE = _int("BONUS_BASE", 500)          # ежедневный бонус
BONUS_STREAK_STEP = _int("BONUS_STREAK_STEP", 250)
BONUS_STREAK_MAX = _int("BONUS_STREAK_MAX", 7)
BONUS_COOLDOWN = _int("BONUS_COOLDOWN", 20 * 60 * 60)

WORK_MIN = _int("WORK_MIN", 80)
WORK_MAX = _int("WORK_MAX", 400)
WORK_COOLDOWN = _int("WORK_COOLDOWN", 3 * 60 * 60)

MIN_BET = _int("MIN_BET", 10)
# 0 = без верхнего предела (ставить можно хоть весь баланс)
MAX_BET = _int("MAX_BET", 0)
# Технический потолок, чтобы числа не переполнили SQLite при выигрыше x1000.
HARD_CAP = _int("HARD_CAP", 10 ** 15)

TRANSFER_MIN = _int("TRANSFER_MIN", 10)
TRANSFER_FEE_PCT = _int("TRANSFER_FEE_PCT", 0)  # комиссия на переводы, %

# ── PvP ─────────────────────────────────────────────────────────────────────
DUEL_TTL = _int("DUEL_TTL", 120)              # сколько живёт открытая дуэль, сек
BATTLE_LOBBY_TIME = _int("BATTLE_LOBBY_TIME", 60)
BATTLE_MIN_PLAYERS = _int("BATTLE_MIN_PLAYERS", 2)

# ── Игры ────────────────────────────────────────────────────────────────────
CRASH_TICK = float(os.getenv("CRASH_TICK", "1.3"))   # сек между обновлениями
CRASH_HOUSE_EDGE = float(os.getenv("CRASH_HOUSE_EDGE", "0.97"))
MINES_DEFAULT = _int("MINES_DEFAULT", 3)
MINES_HOUSE_EDGE = float(os.getenv("MINES_HOUSE_EDGE", "0.97"))


def money(amount: int | float) -> str:
    """1234567 -> '1 234 567 🧃'"""
    return f"{int(amount):,}".replace(",", " ") + f" {CUR_EMOJI}"
