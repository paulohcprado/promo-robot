from __future__ import annotations

import asyncio
import html as html_lib
import json
import logging
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from app.config import Settings
from app.matcher import OfferProcessor
from app.parser import OfferInput, detect_store, extract_best_price, make_fingerprint, parse_brl_price
from app.url_resolver import clean_product_url, resolve_direct_url

logger = logging.getLogger(__name__)

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
}


@dataclass
class SourceStatus:
    name: str
    last_run: str = ""
    last_count: int = 0
    last_error: str = ""


def _walk_json_objects(node: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    stack = [node]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            found.append(current)
            stack.extend(current.values())
        elif isinstance(current, list):
            stack.extend(current)
    return found


def _unwrap_astro_value(val: Any) -> Any:
    """Desembrulha estruturas serializadas pelo Astro ([0, valor] ou [1, lista])."""
    if isinstance(val, list) and len(val) == 2 and val[0] in (0, 1):
        inner = val[1]
        if isinstance(inner, dict):
            return {k: _unwrap_astro_value(v) for k, v in inner.items()}
        if isinstance(inner, list):
            return [_unwrap_astro_value(x) for x in inner]
        return inner
    if isinstance(val, dict):
        return {k: _unwrap_astro_value(v) for k, v in val.items()}
    return val


def parse_pelando_html(html: str, base_url: str = "https://www.pelando.com.br/") -> list[OfferInput]:
    """Extrai ofertas do Pelando com o link DIRETO da loja (sourceUrl) embutido nas ilhas Astro."""
    soup = BeautifulSoup(html, "html.parser")
    offers: list[OfferInput] = []

    # 1) Ilhas Astro (<astro-island props="...">) — contém sourceUrl direto da loja!
    for island in soup.select("astro-island[props]"):
        raw_props = island.get("props")
        if not raw_props:
            continue
        try:
            props_data = json.loads(html_lib.unescape(raw_props))
        except json.JSONDecodeError:
            continue

        unwrapped = _unwrap_astro_value(props_data)
        for obj in _walk_json_objects(unwrapped):
            title = obj.get("title")
            source_url = obj.get("sourceUrl")
            raw_price = obj.get("price")
            if not isinstance(title, str) or len(title.strip()) < 5:
                continue
            price = parse_brl_price(raw_price)
            if price is None or price < 1.0:
                continue
            if not isinstance(source_url, str) or not source_url.startswith("http"):
                slug = obj.get("slug") or ""
                source_url = urljoin(base_url, f"/d/{slug}") if slug else base_url

            store_obj = obj.get("store")
            store_name = ""
            if isinstance(store_obj, dict):
                store_name = str(store_obj.get("name") or "")
            elif isinstance(store_obj, str):
                store_name = store_obj

            clean_url = clean_product_url(source_url)
            store = detect_store(clean_url, f"{store_name} {title}")
            image_url = obj.get("imageUrl") if isinstance(obj.get("imageUrl"), str) else ""

            offers.append(
                OfferInput(
                    title=title,
                    price=price,
                    store=store,
                    url=clean_url,
                    source_type="web",
                    source_name="Pelando",
                    image_url=image_url,
                )
            )

    if offers:
        return _dedupe_inputs(offers)

    # 2) Fallback para __NEXT_DATA__ ou HTML genérico
    return parse_next_data_offers(html, source_name="Pelando", base_url=base_url)


def parse_gatry_html(html: str, base_url: str = "https://gatry.com/") -> list[OfferInput]:
    soup = BeautifulSoup(html, "html.parser")
    offers: list[OfferInput] = []

    articles = soup.select("article.promotions, article, div.promotion-card, div.card-promocao")
    for card in articles:
        title_el = card.select_one("h3 a, h2 a, a.promotion-title, a[href*='/promocao']")
        if not title_el:
            for link in card.select("a[href]"):
                txt = link.get_text(" ", strip=True)
                if len(txt) >= 10:
                    title_el = link
                    break
        if not title_el:
            continue

        title = title_el.get_text(" ", strip=True)
        if len(title) < 5:
            continue

        href = title_el.get("href", "")
        url = urljoin(base_url, href) if href else base_url

        for link in card.select("a[href]"):
            candidate_href = link.get("href", "")
            if candidate_href.startswith("http") and "gatry.com" not in candidate_href.lower():
                url = candidate_href
                break

        price_el = card.select_one(".price, .preco, [class*='price'], [class*='preco'], span.value")
        price_text = price_el.get_text(" ", strip=True) if price_el else card.get_text(" ", strip=True)
        price = extract_best_price(price_text)
        if price is None:
            price = extract_best_price(card.get_text(" ", strip=True))
        if price is None or price < 1.0:
            continue

        store_el = card.select_one(".store, .loja, [class*='store'], [class*='loja']")
        store_text = store_el.get_text(" ", strip=True) if store_el else ""
        clean_url = clean_product_url(url)
        store = detect_store(clean_url, f"{store_text} {title}")

        img_el = card.select_one("img[src]")
        image_url = urljoin(base_url, img_el["src"]) if img_el and img_el.get("src") else ""

        offers.append(
            OfferInput(
                title=title,
                price=price,
                store=store,
                url=clean_url,
                source_type="web",
                source_name="Gatry",
                raw_text=card.get_text(" ", strip=True)[:600],
                image_url=image_url,
            )
        )

    return _dedupe_inputs(offers)


def parse_next_data_offers(
    html: str,
    source_name: str,
    base_url: str,
) -> list[OfferInput]:
    """Extrai ofertas de páginas Next.js (__NEXT_DATA__) como Promobit."""
    soup = BeautifulSoup(html, "html.parser")
    offers: list[OfferInput] = []

    script = soup.find("script", id="__NEXT_DATA__")
    if script and script.string:
        try:
            data = json.loads(script.string)
            for obj in _walk_json_objects(data):
                title = obj.get("title") or obj.get("offerTitle") or obj.get("name")
                raw_price = (
                    obj.get("price")
                    if obj.get("price") is not None
                    else obj.get("offerPrice")
                    if obj.get("offerPrice") is not None
                    else obj.get("currentPrice")
                )
                if not isinstance(title, str) or len(title.strip()) < 6:
                    continue

                price = parse_brl_price(raw_price)
                if price is None or price < 1.0:
                    continue

                raw_url = (
                    obj.get("sourceUrl")
                    or obj.get("offerUrl")
                    or obj.get("url")
                    or obj.get("slug")
                    or ""
                )
                # Promobit: usa /Redirect/to/{offerId}/ para depois resolver para o link direto da loja!
                if not raw_url and source_name.lower() == "promobit" and obj.get("offerId"):
                    raw_url = f"/Redirect/to/{obj['offerId']}/"
                elif not raw_url and isinstance(obj.get("offerSlug"), str) and obj.get("offerSlug"):
                    raw_url = f"/oferta/{obj['offerSlug'].lstrip('/')}"

                if isinstance(raw_url, str) and raw_url:
                    url = raw_url if raw_url.startswith("http") else urljoin(base_url, raw_url)
                else:
                    url = base_url

                store_val = obj.get("store") or obj.get("storeName") or obj.get("merchant") or ""
                if isinstance(store_val, dict):
                    store_val = store_val.get("name") or store_val.get("title") or ""
                store = detect_store(url, f"{store_val} {title}")

                img_val = obj.get("image") or obj.get("photo") or obj.get("imageUrl") or ""
                if isinstance(img_val, dict):
                    img_val = img_val.get("url") or img_val.get("src") or ""
                image_url = img_val if isinstance(img_val, str) and img_val.startswith("http") else ""

                offers.append(
                    OfferInput(
                        title=title,
                        price=price,
                        store=store,
                        url=url,
                        source_type="web",
                        source_name=source_name,
                        image_url=image_url,
                    )
                )
        except Exception as exc:
            logger.debug("Falha ao ler __NEXT_DATA__ de %s: %s", source_name, exc)

    if offers:
        return _dedupe_inputs(offers)

    # Fallback genérico em HTML
    for card in soup.select("article, li, div[data-testid*='offer'], div[class*='offer']"):
        text = card.get_text(" ", strip=True)
        if "R$" not in text or len(text) < 15:
            continue
        price = extract_best_price(text)
        if price is None or price < 1.0:
            continue
        link = card.select_one("a[href]")
        if not link:
            continue
        title = link.get_text(" ", strip=True)
        if len(title) < 6:
            heading = card.select_one("h2, h3, h4")
            title = heading.get_text(" ", strip=True) if heading else text[:120]
        href = link.get("href", "")
        url = urljoin(base_url, href) if href else base_url
        offers.append(
            OfferInput(
                title=title,
                price=price,
                store=detect_store(url, text),
                url=url,
                source_type="web",
                source_name=source_name,
                raw_text=text[:600],
            )
        )

    return _dedupe_inputs(offers)


def parse_rss_xml(xml_text: str, source_name: str) -> list[OfferInput]:
    offers: list[OfferInput] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return offers

    items = root.findall(".//item")
    if not items:
        items = root.findall(".//{http://www.w3.org/2005/Atom}entry")

    for item in items[:40]:
        title = (
            item.findtext("title")
            or item.findtext("{http://www.w3.org/2005/Atom}title")
            or ""
        ).strip()
        link = (item.findtext("link") or "").strip()
        if not link:
            link_el = item.find("{http://www.w3.org/2005/Atom}link")
            if link_el is not None:
                link = link_el.attrib.get("href", "").strip()
        desc = (
            item.findtext("description")
            or item.findtext("{http://www.w3.org/2005/Atom}summary")
            or ""
        ).strip()
        clean_desc = BeautifulSoup(desc, "html.parser").get_text(" ", strip=True) if desc else ""
        full_text = f"{title}\n{clean_desc}"
        price = extract_best_price(full_text)
        if not title or price is None or price < 1.0:
            continue
        clean_url = clean_product_url(link)
        offers.append(
            OfferInput(
                title=title,
                price=price,
                store=detect_store(clean_url, full_text),
                url=clean_url,
                source_type="rss",
                source_name=source_name,
                raw_text=clean_desc[:600],
            )
        )
    return _dedupe_inputs(offers)


def _dedupe_inputs(items: list[OfferInput]) -> list[OfferInput]:
    seen: set[str] = set()
    unique: list[OfferInput] = []
    for item in items:
        if item.fingerprint not in seen:
            seen.add(item.fingerprint)
            unique.append(item)
    return unique


async def _resolve_offer_urls(
    offers: list[OfferInput],
    client: httpx.AsyncClient,
) -> list[OfferInput]:
    """Resolve links de redirecionamento/encurtadores em paralelo até a URL direta do produto."""
    sem = asyncio.Semaphore(6)

    async def _one(offer: OfferInput) -> OfferInput:
        async with sem:
            if not offer.url:
                return offer
            resolved = await resolve_direct_url(offer.url, client=client)
            if resolved and resolved != offer.url:
                offer.url = resolved
                detected = detect_store(resolved, offer.title)
                if detected != "Loja Online":
                    offer.store = detected
                offer.fingerprint = make_fingerprint(offer.title, offer.price, offer.url, offer.store)
            return offer

    resolved_list = await asyncio.gather(*(_one(o) for o in offers))
    return _dedupe_inputs(list(resolved_list))


class WebScraperManager:
    def __init__(self, settings: Settings, processor: OfferProcessor) -> None:
        self.settings = settings
        self.processor = processor
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self.statuses: dict[str, SourceStatus] = {}

    async def start(self) -> None:
        if not self.settings.enable_web_scrapers:
            logger.info("Coleta web desativada (ENABLE_WEB_SCRAPERS=false).")
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._loop(), name="web_scraper_loop")
        logger.info(
            "Coletor web iniciado (fontes=%s, rss=%d, intervalo=%ds).",
            ",".join(self.settings.web_sources),
            len(self.settings.rss_feeds),
            self.settings.scrape_interval_seconds,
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
        await asyncio.sleep(2)
        while not self._stop_event.is_set():
            try:
                await self.run_once(notify=True)
            except Exception as exc:
                logger.warning("Erro no ciclo de coleta web: %s", exc)
            try:
                await asyncio.wait_for(
                    self._stop_event.wait(),
                    timeout=self.settings.scrape_interval_seconds,
                )
            except asyncio.TimeoutError:
                continue

    async def run_once(self, notify: bool = True) -> dict[str, Any]:
        collected: list[OfferInput] = []
        async with httpx.AsyncClient(
            headers=DEFAULT_HEADERS,
            timeout=25.0,
            follow_redirects=True,
        ) as client:
            for source in self.settings.web_sources:
                source_key = source.lower().strip()
                now_str = datetime.now(timezone.utc).isoformat(timespec="seconds")
                try:
                    items = await self._fetch_builtin_source(client, source_key)
                    items = await _resolve_offer_urls(items, client=client)
                    self.statuses[source_key] = SourceStatus(
                        name=source_key.capitalize(),
                        last_run=now_str,
                        last_count=len(items),
                    )
                    collected.extend(items)
                except Exception as exc:
                    logger.warning("Erro ao coletar %s: %s", source_key, exc)
                    self.statuses[source_key] = SourceStatus(
                        name=source_key.capitalize(),
                        last_run=now_str,
                        last_count=0,
                        last_error=str(exc)[:120],
                    )

            for feed_url in self.settings.rss_feeds:
                label = re.sub(r"^https?://(www\.)?", "", feed_url).split("/")[0]
                now_str = datetime.now(timezone.utc).isoformat(timespec="seconds")
                try:
                    resp = await client.get(feed_url)
                    resp.raise_for_status()
                    items = parse_rss_xml(resp.text, source_name=f"RSS {label}")
                    items = await _resolve_offer_urls(items, client=client)
                    self.statuses[f"rss:{label}"] = SourceStatus(
                        name=f"RSS {label}",
                        last_run=now_str,
                        last_count=len(items),
                    )
                    collected.extend(items)
                except Exception as exc:
                    logger.warning("Erro no RSS %s: %s", feed_url, exc)
                    self.statuses[f"rss:{label}"] = SourceStatus(
                        name=f"RSS {label}",
                        last_run=now_str,
                        last_count=0,
                        last_error=str(exc)[:120],
                    )

        summary = await self.processor.process_batch(collected, notify=notify)
        logger.info(
            "Coleta web concluída: %d ofertas lidas, %d novas, %d alerta(s) disparado(s).",
            summary["total"],
            summary["new_offers"],
            summary["matches"],
        )
        return summary

    async def _fetch_builtin_source(
        self,
        client: httpx.AsyncClient,
        source_key: str,
    ) -> list[OfferInput]:
        if source_key == "gatry":
            resp = await client.get("https://gatry.com/")
            resp.raise_for_status()
            return parse_gatry_html(resp.text, base_url="https://gatry.com/")

        if source_key == "pelando":
            resp = await client.get("https://www.pelando.com.br/recentes")
            resp.raise_for_status()
            return parse_pelando_html(resp.text, base_url="https://www.pelando.com.br/")

        if source_key == "promobit":
            resp = await client.get("https://www.promobit.com.br/")
            resp.raise_for_status()
            return parse_next_data_offers(
                resp.text,
                source_name="Promobit",
                base_url="https://www.promobit.com.br/",
            )

        logger.warning("Fonte web desconhecida ignorada: %s", source_key)
        return []
