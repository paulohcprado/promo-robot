from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from app.config import BASE_DIR, Settings
from app.matcher import OfferProcessor
from app.parser import detect_store, make_fingerprint, parse_telegram_message
from app.url_resolver import resolve_direct_url

logger = logging.getLogger(__name__)


def _parse_channel_target(raw: str) -> str | int:
    cleaned = raw.strip()
    if cleaned.startswith("https://t.me/") or cleaned.startswith("http://t.me/"):
        cleaned = cleaned.rstrip("/").split("/")[-1]
    if cleaned.lstrip("-").isdigit():
        return int(cleaned)
    return cleaned


class TelegramChannelListener:
    """
    Ouve canais e grupos de ofertas do Telegram em tempo real via Telethon (MTProto).
    Exige uma sessão autorizada previamente com `scripts/login_telegram.py`.
    """

    def __init__(self, settings: Settings, processor: OfferProcessor) -> None:
        self.settings = settings
        self.processor = processor
        self._client: Any = None
        self.connected_channels: list[str] = []
        self.last_error: str = ""

    @property
    def session_path(self) -> Path:
        data_dir = BASE_DIR / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        return data_dir / "telegram_listener"

    @property
    def is_running(self) -> bool:
        return self._client is not None and self._client.is_connected()

    async def start(self) -> None:
        if not self.settings.enable_telegram_listener:
            logger.info("Ouvinte de canais do Telegram desativado (ENABLE_TELEGRAM_LISTENER=false).")
            return

        if not self.settings.has_telegram_listener_credentials:
            self.last_error = "Preencha TELEGRAM_API_ID, TELEGRAM_API_HASH e TELEGRAM_CHANNELS no .env."
            logger.warning("Ouvinte do Telegram não iniciado: %s", self.last_error)
            return

        try:
            from telethon import TelegramClient, events
            from telethon.tl.types import KeyboardButtonUrl, MessageEntityTextUrl
        except ImportError as exc:
            self.last_error = f"Telethon não instalado: {exc}"
            logger.warning(self.last_error)
            return

        client = TelegramClient(
            str(self.session_path),
            self.settings.telegram_api_id,
            self.settings.telegram_api_hash,
        )
        await client.connect()
        if not await client.is_user_authorized():
            await client.disconnect()
            self.last_error = (
                "Sessão do Telegram ainda não autorizada. "
                "Execute: .venv\\Scripts\\python.exe scripts\\login_telegram.py"
            )
            logger.warning(self.last_error)
            return

        targets = [_parse_channel_target(ch) for ch in self.settings.telegram_channels]
        resolved_entities = []
        self.connected_channels = []
        for target in targets:
            try:
                entity = await client.get_entity(target)
                resolved_entities.append(entity)
                label = getattr(entity, "title", None) or getattr(entity, "username", None) or str(target)
                self.connected_channels.append(str(label))
            except Exception as exc:
                logger.warning("Não foi possível acessar o canal/grupo '%s': %s", target, exc)

        if not resolved_entities:
            await client.disconnect()
            self.last_error = "Nenhum canal/grupo listado em TELEGRAM_CHANNELS pôde ser acessado."
            logger.warning(self.last_error)
            return

        @client.on(events.NewMessage(chats=resolved_entities))
        async def _on_new_message(event: Any) -> None:
            try:
                text = event.raw_text or ""
                urls_from_entities: list[str] = []

                # Extrai URLs de links formatados no texto
                if event.message and event.message.entities:
                    for ent in event.message.entities:
                        if isinstance(ent, MessageEntityTextUrl) and ent.url:
                            urls_from_entities.append(ent.url)

                # Extrai URLs de botões inline ("Comprar", "Ir para oferta", etc.)
                if event.message and event.message.reply_markup:
                    rows = getattr(event.message.reply_markup, "rows", []) or []
                    for row in rows:
                        for btn in getattr(row, "buttons", []) or []:
                            if isinstance(btn, KeyboardButtonUrl) and btn.url:
                                urls_from_entities.append(btn.url)

                chat = await event.get_chat()
                chat_name = getattr(chat, "title", None) or getattr(chat, "username", None) or "Telegram"
                username = getattr(chat, "username", None)
                fallback_url = f"https://t.me/{username}/{event.id}" if username else ""

                offer = parse_telegram_message(
                    text=text,
                    source_name=f"TG: {chat_name}",
                    fallback_url=fallback_url,
                    urls_from_entities=urls_from_entities,
                )
                if offer is not None:
                    if offer.url:
                        direct_url = await resolve_direct_url(offer.url)
                        if direct_url and direct_url != offer.url:
                            offer.url = direct_url
                            detected = detect_store(direct_url, text)
                            if detected != "Loja Online":
                                offer.store = detected
                            offer.fingerprint = make_fingerprint(
                                offer.title, offer.price, offer.url, offer.store
                            )
                    await self.processor.process_offer(offer, notify=True)
            except Exception as exc:
                logger.warning("Erro ao processar mensagem de canal do Telegram: %s", exc)

        self._client = client
        self.last_error = ""
        logger.info(
            "Ouvinte do Telegram ativo em tempo real para %d canal(is): %s",
            len(self.connected_channels),
            ", ".join(self.connected_channels),
        )

    async def stop(self) -> None:
        if self._client is not None:
            await self._client.disconnect()
            self._client = None
