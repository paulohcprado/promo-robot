from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "sim", "on"}


def _as_list(value: str | None) -> list[str]:
    if not value:
        return []
    return [item.strip() for item in value.split(",") if item.strip()]


def _as_int_set(value: str | None) -> set[int]:
    result: set[int] = set()
    for item in _as_list(value):
        try:
            result.add(int(item))
        except ValueError:
            continue
    return result


DEFAULT_PUBLIC_TG_CHANNELS = [
    "nerdofertas",
    "escolhasegura",
    "benchpromos",
    "promotop",
    "ofertasadrenaline",
    "pechinchou",
    "nerdcupons",
    "ofertasdecomputador",
    "boletando",
    "cuponomia",
    "guigapromos",
    "ofertasbrasil",
    "OfertasDosPequenos",
    "ofertasdodia",
    "babypromo",
    "meupcnet",
    "ofertasrelampago",
    "petpromocoes",
]


@dataclass
class Settings:
    bot_token: str = ""
    allowed_user_ids: set[int] = field(default_factory=set)

    webapp_url: str = ""
    web_host: str = "127.0.0.1"
    web_port: int = 8000
    allow_local_preview: bool = False
    local_preview_user_id: int = 10001
    max_alerts_per_user: int = 30
    manual_scrape_cooldown_seconds: int = 60

    enable_web_scrapers: bool = True
    scrape_interval_seconds: int = 180
    web_sources: list[str] = field(default_factory=lambda: ["pelando", "promobit"])
    rss_feeds: list[str] = field(default_factory=list)

    enable_telegram_public_channels: bool = True
    telegram_public_interval_seconds: int = 150
    telegram_public_channels: list[str] = field(default_factory=lambda: list(DEFAULT_PUBLIC_TG_CHANNELS))

    enable_telegram_listener: bool = False
    telegram_api_id: int | None = None
    telegram_api_hash: str = ""
    telegram_phone: str = ""
    telegram_channels: list[str] = field(default_factory=list)

    database_path: Path = BASE_DIR / "data" / "promo_robot.db"
    log_level: str = "INFO"

    @property
    def has_valid_bot_token(self) -> bool:
        token = self.bot_token.strip()
        return bool(token) and ":" in token and not token.startswith("SEU_TOKEN")

    @property
    def has_https_webapp(self) -> bool:
        return self.webapp_url.strip().lower().startswith("https://")

    @property
    def has_telegram_listener_credentials(self) -> bool:
        return bool(
            self.enable_telegram_listener
            and self.telegram_api_id
            and self.telegram_api_hash.strip()
            and self.telegram_channels
        )

    def is_user_allowed(self, user_id: int) -> bool:
        if not self.allowed_user_ids:
            return True
        return user_id in self.allowed_user_ids


def load_settings() -> Settings:
    raw_api_id = os.getenv("TELEGRAM_API_ID", "").strip()
    api_id: int | None = None
    if raw_api_id.isdigit():
        api_id = int(raw_api_id)

    db_raw = os.getenv("DATABASE_PATH", "data/promo_robot.db").strip() or "data/promo_robot.db"
    db_path = Path(db_raw)
    if not db_path.is_absolute():
        db_path = BASE_DIR / db_path

    sources = _as_list(os.getenv("WEB_SOURCES", "pelando,promobit"))
    if not sources:
        sources = ["pelando", "promobit"]

    public_channels_raw = os.getenv("TELEGRAM_PUBLIC_CHANNELS")
    if public_channels_raw is None:
        public_channels = list(DEFAULT_PUBLIC_TG_CHANNELS)
    else:
        public_channels = _as_list(public_channels_raw)

    return Settings(
        bot_token=os.getenv("BOT_TOKEN", "").strip(),
        allowed_user_ids=_as_int_set(os.getenv("ALLOWED_USER_IDS")),
        webapp_url=os.getenv("WEBAPP_URL", "").strip().rstrip("/"),
        web_host=os.getenv("WEB_HOST", "127.0.0.1").strip() or "127.0.0.1",
        web_port=int(os.getenv("WEB_PORT", "8000") or "8000"),
        allow_local_preview=_as_bool(os.getenv("ALLOW_LOCAL_PREVIEW"), default=False),
        local_preview_user_id=int(os.getenv("LOCAL_PREVIEW_USER_ID", "10001") or "10001"),
        max_alerts_per_user=max(0, int(os.getenv("MAX_ALERTS_PER_USER", "30") or "30")),
        manual_scrape_cooldown_seconds=max(
            10, int(os.getenv("MANUAL_SCRAPE_COOLDOWN_SECONDS", "60") or "60")
        ),
        enable_web_scrapers=_as_bool(os.getenv("ENABLE_WEB_SCRAPERS"), default=True),
        scrape_interval_seconds=max(30, int(os.getenv("SCRAPE_INTERVAL_SECONDS", "180") or "180")),
        web_sources=[s.lower() for s in sources],
        rss_feeds=_as_list(os.getenv("RSS_FEEDS")),
        enable_telegram_public_channels=_as_bool(
            os.getenv("ENABLE_TELEGRAM_PUBLIC_CHANNELS"), default=True
        ),
        telegram_public_interval_seconds=max(
            60, int(os.getenv("TELEGRAM_PUBLIC_INTERVAL_SECONDS", "150") or "150")
        ),
        telegram_public_channels=public_channels,
        enable_telegram_listener=_as_bool(os.getenv("ENABLE_TELEGRAM_LISTENER"), default=False),
        telegram_api_id=api_id,
        telegram_api_hash=os.getenv("TELEGRAM_API_HASH", "").strip(),
        telegram_phone=os.getenv("TELEGRAM_PHONE", "").strip(),
        telegram_channels=_as_list(os.getenv("TELEGRAM_CHANNELS")),
        database_path=db_path,
        log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper(),
    )
