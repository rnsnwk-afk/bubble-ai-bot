from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand

from bot.config import load_config
from bot.db import Database
from bot.handlers import chat, menu
from bot.services.ai import build_ai
from bot.services.models import Catalog
from bot.ui import PremiumFallbackMiddleware


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load_config()
    db = Database(cfg.db_path)
    ai = build_ai(cfg)
    bot = Bot(cfg.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    bot.session.middleware(PremiumFallbackMiddleware())
    try:
        await db.connect()
        dp = Dispatcher()
        catalog = Catalog(cfg)
        await catalog.refresh()
        dp["db"], dp["cfg"], dp["ai"], dp["catalog"] = db, cfg, ai, catalog
        dp.include_routers(menu.router, chat.router)          # menu buttons win over free text
        await bot.set_my_commands([BotCommand(command="new", description="Новый диалог"),
                                   BotCommand(command="model", description="Выбрать нейросеть"),
                                   BotCommand(command="mode", description="Режим ответа"),
                                   BotCommand(command="settings", description="Веб-поиск и глубина"),
                                   BotCommand(command="premium", description="Premium"),
                                   BotCommand(command="profile", description="Профиль и лимиты"),
                                   BotCommand(command="help", description="Как пользоваться")])
        if cfg.demo_payments:
            logging.warning("DEMO_PAYMENTS=1: demo Premium button is ON. Never use this in production!")
        me = await bot.get_me()
        logging.info("Bot @%s started (AI: %s; free %d, paid %d models)", me.username, ai.name,
                     len(catalog.free), len(catalog.paid))
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types(), handle_as_tasks=True)
    finally:
        await ai.close()
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
