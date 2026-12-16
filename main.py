from __future__ import annotations

import asyncio
import logging
import signal
import sys

import uvicorn

from app.bot import PromoTelegramBot
from app.collectors.telegram_listener import TelegramChannelListener
from app.collectors.telegram_public import TelegramPublicChannelCollector
from app.collectors.web_scrapers import WebScraperManager
from app.config import load_settings
from app.database import Database
from app.matcher import OfferProcessor, ScrapeCoordinator
from app.webapp import create_web_app


def configure_logging(level_name: str) -> None:
    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("telegram").setLevel(logging.WARNING)


async def run() -> None:
    settings = load_settings()
    configure_logging(settings.log_level)
    logger = logging.getLogger("promo_robot")

    db = Database(settings.database_path)
    await db.connect()

    bot_holder: dict[str, PromoTelegramBot | None] = {"bot": None}

    async def on_match(alert, offer) -> None:
        bot = bot_holder["bot"]
        if bot is not None:
            await bot.notify_match(alert, offer)

    processor = OfferProcessor(db=db, on_match=on_match)
    coordinator = ScrapeCoordinator(cooldown_seconds=settings.manual_scrape_cooldown_seconds)
    web_scraper = WebScraperManager(settings=settings, processor=processor)
    tg_public = TelegramPublicChannelCollector(settings=settings, processor=processor)
    tg_listener = TelegramChannelListener(settings=settings, processor=processor)
    bot = PromoTelegramBot(
        settings=settings,
        db=db,
        processor=processor,
        web_scraper=web_scraper,
        tg_public=tg_public,
        tg_listener=tg_listener,
        scrape_coordinator=coordinator,
    )
    bot_holder["bot"] = bot

    fastapi_app = create_web_app(
        settings=settings,
        db=db,
        processor=processor,
        web_scraper=web_scraper,
        tg_public=tg_public,
        tg_listener=tg_listener,
        scrape_coordinator=coordinator,
    )

    uvicorn_config = uvicorn.Config(
        fastapi_app,
        host=settings.web_host,
        port=settings.web_port,
        log_level="warning",
    )
    server = uvicorn.Server(uvicorn_config)

    logger.info("Iniciando PromoRobot...")
    await bot.start()
    await web_scraper.start()
    await tg_public.start()
    await tg_listener.start()

    logger.info(
        "Mini App local disponível em: http://%s:%d",
        settings.web_host,
        settings.web_port,
    )

    try:
        await server.serve()
    finally:
        logger.info("Encerrando PromoRobot...")
        await tg_listener.stop()
        await tg_public.stop()
        await web_scraper.stop()
        await bot.stop()
        await db.close()
        logger.info("PromoRobot encerrado com segurança.")


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        sys.exit(0)
