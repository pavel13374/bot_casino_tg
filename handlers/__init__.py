# -*- coding: utf-8 -*-
from aiogram import Router

from handlers import admin, common, economy, games, pvp, tops


def build_router() -> Router:
    root = Router(name="root")
    root.include_router(admin.router)
    root.include_router(economy.router)
    root.include_router(games.router)
    root.include_router(pvp.router)
    root.include_router(tops.router)
    root.include_router(common.router)
    return root
