from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import httpx
from bs4 import BeautifulSoup

from app.collectors.web_scrapers import DEFAULT_HEADERS
from app.config import Settings
from app.matcher import OfferProcessor
from app.parser import OfferInput, detect_store, make_fingerprint, parse_telegram_message
from app.url_resolver import resolve_direct_url

logger = logging.getLogger(__name__)


@dataclass
class PublicChannelStatus:
    username: str
    title: str = ""
    last_run: str = ""
    last_count: int = 0
    last_error: str = ""


def normalize_channel_username(raw: str) -> str:
    cleaned = raw.strip()
    for prefix in ("https://t.me/s/", "http://t.me/s/", "https://t.me/", "http://t.me/", "@"):
        if cleaned.lower().startswith(prefix):
            cleaned = cleaned[len(prefix) :]
    return cleaned.strip("/ ").split("/")[0]


def parse_public_channel_html(
    html: str,
    username: str,
    max_messages: int = 12,
) -> tuple[str, list[OfferInput]]:
    """Extrai ofertas recentes da página pública oficial https://t.me/s/<username>."""
    soup = BeautifulSoup(html, "html.parser")
    title_el = soup.select_one(".tgme_channel_info_header_title")
    channel_title = title_el.get_text(" ", strip=True) if title_el else f"@{username}"

    wraps = soup.select(".tgme_widget_message_wrap")
    if not wraps:
        return channel_title, []

    offers: list[OfferInput] = []
    seen_fp: set[str] = set()

    for wrap in wraps[-max_messages:]:
        msg_el = wrap.select_one(".tgme_widget_message")
        text_el = wrap.select_one(".tgme_widget_message_text")
        if not text_el:
            continue

        # Preserva quebras de linha (<br>) para o parser separar título e preço corretamente
        for br in text_el.find_all("br"):
            br.replace_with("\n")
        text = text_el.get_text("", strip=False).strip()
        if not text:
            continue

        urls_from_entities: list[str] = []
        # Links no corpo da mensagem + botões inline públicos da mensagem
        for link in wrap.select(".tgme_widget_message_text a[href], .tgme_widget_message_inline_keyboard a[href]"):
            href = (link.get("href") or "").strip()
            if href.startswith(("http://", "https://")) and href not in urls_from_entities:
                urls_from_entities.append(href)

        post_link = ""
        date_link = wrap.select_one("a.tgme_widget_message_date[href]")
        if date_link and date_link.get("href"):
            post_link = date_link["href"].strip()
        elif msg_el and msg_el.get("data-post"):
            post_link = f"https://t.me/{msg_el['data-post']}"

        offer = parse_telegram_message(
            text=text,
            source_name=f"TG: @{username}",
            fallback_url=post_link,
            urls_from_entities=urls_from_entities,
        )
        if offer is None or offer.price is None or offer.price < 1.0:
            continue
        if offer.fingerprint not in seen_fp:
            seen_fp.add(offer.fingerprint)
            offers.append(offer)

    return channel_title, offers


class TelegramPublicChannelCollector:
    """
    Lê canais públicos do Telegram via https://t.me/s/<canal> sem precisar de conta,
    api_id, api_hash ou risco de banimento, e resolve os links direto para a loja.
    """

    def __init__(self, settings: Settings, processor: OfferProcessor) -> None:
        self.settings = settings
        self.processor = processor
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self.statuses: dict[str, PublicChannelStatus] = {}

    @property
    def channels(self) -> list[str]:
        out: list[str] = []
        for ch in self.settings.telegram_public_channels:
            u = normalize_channel_username(ch)
            if u and u.lower() not in {x.lower() for x in out}:
                out.append(u)
        return out

    async def start(self) -> None:
        if not self.settings.enable_telegram_public_channels or not self.channels:
            logger.info("Coletor de canais públicos do Telegram desativado ou sem canais configurados.")
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._loop(), name="telegram_public_loop")
        logger.info(
            "Coletor de canais públicos do Telegram iniciado (%d canais, intervalo=%ds).",
            len(self.channels),
            self.settings.telegram_public_interval_seconds,
        )

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _loop(self) -> None:
        await asyncio.sleep(5)
        while not self._stop_event.is_set():
            try:
                await self.run_once(notify=True)
            except Exception as exc:
                logger.warning("Erro no ciclo de canais públicos do Telegram: %s", exc)
            try:
                await asyncio.wait_for(
                    self._stop_event.wait(),
                    timeout=self.settings.telegram_public_interval_seconds,
                )
            except asyncio.TimeoutError:
                continue

    async def run_once(self, notify: bool = True, max_per_channel: int = 8) -> dict[str, Any]:
        channel_list = self.channels
        if not channel_list:
            return {"total": 0, "new_offers": 0, "matches": 0, "channels": 0}

        fetch_sem = asyncio.Semaphore(6)
        resolve_sem = asyncio.Semaphore(8)
        all_offers: list[OfferInput] = []

        async with httpx.AsyncClient(
            headers=DEFAULT_HEADERS,
            timeout=15.0,
            follow_redirects=True,
        ) as client:
            async def fetch_channel(username: str) -> list[OfferInput]:
                async with fetch_sem:
                    now_str = datetime.now(timezone.utc).isoformat(timespec="seconds")
                    try:
                        resp = await client.get(f"https://t.me/s/{username}")
                        resp.raise_for_status()
                        title, items = parse_public_channel_html(
                            resp.text,
                            username=username,
                            max_messages=max_per_channel,
                        )
                        self.statuses[username] = PublicChannelStatus(
                            username=username,
                            title=title,
                            last_run=now_str,
                            last_count=len(items),
                        )
                        return items
                    except Exception as exc:
                        self.statuses[username] = PublicChannelStatus(
                            username=username,
                            last_run=now_str,
                            last_count=0,
                            last_error=str(exc)[:100],
                        )
                        return []

            per_channel_results = await asyncio.gather(*(fetch_channel(ch) for ch in channel_list))
            for items in per_channel_results:
                all_offers.extend(items)

            # Resolve links encurtados / afiliados dos canais para o link DIRETO da loja
            async def resolve_one(offer: OfferInput) -> OfferInput:
                async with resolve_sem:
                    if offer.url:
                        direct = await resolve_direct_url(offer.url, client=client)
                        if direct and direct != offer.url:
                            offer.url = direct
                            detected = detect_store(direct, f"{offer.title} {offer.raw_text}")
                            if detected != "Loja Online":
                                offer.store = detected
                            offer.fingerprint = make_fingerprint(
                                offer.title, offer.price, offer.url, offer.store
                            )
                    return offer

            resolved = await asyncio.gather(*(resolve_one(o) for o in all_offers))

        # Deduplica entre canais diferentes (muitos canais postam a mesma oferta!)
        seen: set[str] = set()
        unique_offers: list[OfferInput] = []
        for offer in resolved:
            if offer.fingerprint not in seen:
                seen.add(offer.fingerprint)
                unique_offers.append(offer)

        summary = await self.processor.process_batch(unique_offers, notify=notify)
        summary["channels"] = len(channel_list)
        logger.info(
            "Canais públicos do Telegram (%d): %d ofertas únicas, %d novas, %d alerta(s).",
            len(channel_list),
            summary["total"],
            summary["new_offers"],
            summary["matches"],
        )
        return summary
