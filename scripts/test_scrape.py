"""Testa uma rodada de coleta nos sites configurados e imprime amostras."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.collectors.web_scrapers import WebScraperManager
from app.config import load_settings
from app.database import Database
from app.matcher import OfferProcessor


async def main() -> None:
    settings = load_settings()
    test_db = ROOT_DIR / "data" / "_scrape_check.db"
    if test_db.exists():
        test_db.unlink()

    db = Database(test_db)
    await db.connect()
    try:
        mgr = WebScraperManager(settings=settings, processor=OfferProcessor(db))
        summary = await mgr.run_once(notify=False)
        print("Resumo:", summary)
        for key, st in mgr.statuses.items():
            print(f" - {key}: {st.last_count} ofertas | erro={st.last_error or 'nenhum'}")
        print("\nAmostra de ofertas capturadas:")
        for o in await db.get_recent_offers(limit=10):
            print(f" [{o['source_name']}] R$ {o['price']} | {o['store']} | {o['title'][:55]} | {o['url']}")
    finally:
        await db.close()
        for p in (test_db, Path(f"{test_db}-wal"), Path(f"{test_db}-shm")):
            if p.exists():
                p.unlink()


if __name__ == "__main__":
    asyncio.run(main())
