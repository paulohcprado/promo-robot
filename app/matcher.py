from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from app.database import Database
from app.parser import OfferInput, normalize_text

logger = logging.getLogger(__name__)

NotifyCallback = Callable[[dict[str, Any], dict[str, Any]], Awaitable[None]]


class ScrapeCoordinator:
    """Evita coletas manuais simultâneas ou spam em modo público."""

    def __init__(self, cooldown_seconds: int = 60) -> None:
        self.cooldown_seconds = cooldown_seconds
        self._lock = asyncio.Lock()
        self._last_manual_run: float = 0.0

    def seconds_remaining(self) -> int:
        if self._last_manual_run <= 0:
            return 0
        elapsed = time.monotonic() - self._last_manual_run
        rem = self.cooldown_seconds - elapsed
        return max(0, int(rem))

    async def run_manual(
        self,
        web_scraper: Any = None,
        tg_public: Any = None,
        enable_web: bool = True,
        enable_tg_public: bool = True,
    ) -> dict[str, Any]:
        remaining = self.seconds_remaining()
        if remaining > 0:
            return {
                "throttled": True,
                "retry_after": remaining,
                "total": 0,
                "new_offers": 0,
                "matches": 0,
            }

        if self._lock.locked():
            return {
                "throttled": True,
                "retry_after": 10,
                "total": 0,
                "new_offers": 0,
                "matches": 0,
            }

        async with self._lock:
            remaining = self.seconds_remaining()
            if remaining > 0:
                return {
                    "throttled": True,
                    "retry_after": remaining,
                    "total": 0,
                    "new_offers": 0,
                    "matches": 0,
                }
            self._last_manual_run = time.monotonic()
            total = 0
            new_offers = 0
            matches = 0
            if web_scraper and enable_web:
                s_web = await web_scraper.run_once(notify=True)
                total += s_web["total"]
                new_offers += s_web["new_offers"]
                matches += s_web["matches"]
            if tg_public and enable_tg_public:
                s_tg = await tg_public.run_once(notify=True)
                total += s_tg["total"]
                new_offers += s_tg["new_offers"]
                matches += s_tg["matches"]
            return {
                "throttled": False,
                "retry_after": 0,
                "total": total,
                "new_offers": new_offers,
                "matches": matches,
            }


def build_effective_keywords(name: str, keywords: str | None) -> str:
    """
    Combina o nome do produto com palavras-chave extras quando o usuário digita apenas
    um complemento (ex: produto='Fralda Pampers' + keywords='xg' -> 'Fralda Pampers xg').
    Mantém o texto original se já incluir palavras do produto ou usar vírgula (sinônimos).
    """
    clean_name = (name or "").strip()
    clean_kw = (keywords or "").strip()
    if not clean_kw:
        return clean_name
    if not clean_name:
        return clean_kw
    if "," in clean_kw:
        return clean_kw

    name_tokens = [t for t in normalize_text(clean_name).split() if len(t) >= 3]
    kw_positives = [
        tok
        for part in clean_kw.split()
        if not part.startswith("-")
        for tok in normalize_text(part).split()
    ]
    kw_set = set(kw_positives)

    # Se nenhuma palavra principal do produto está nas palavras-chave digitadas,
    # trata o que foi digitado como complemento do produto (ex: "xg" ou "-pants")
    if name_tokens and not any(nt in kw_set or any(nt in k for k in kw_positives) for nt in name_tokens):
        return f"{clean_name} {clean_kw}".strip()

    return clean_kw


def _token_in_text(token: str, normalized_text: str, text_tokens: set[str]) -> bool:
    if not token:
        return True
    # Tokens curtos (ex: "xg", "g", "3", "m", "p") precisam bater como palavra inteira
    if len(token) <= 2:
        return token in text_tokens
    # Tokens maiores aceitam substring (ex: "fralda" casa com "fraldas")
    return token in normalized_text


def offer_matches_alert(offer: dict[str, Any], alert: dict[str, Any]) -> bool:
    """
    Regras de correspondência:
    - A oferta precisa ter preço válido dentro da faixa [min_price, max_price].
    - Palavras-chave separadas por vírgula funcionam como alternativas (OU).
      Ex: "pampers xg, pampers xxg"
    - Palavras dentro de um mesmo grupo precisam todas existir (E).
    - Palavras iniciadas com "-" funcionam como exclusão global.
      Ex: "pampers xg -pants"
    """
    price = offer.get("price")
    if price is None:
        return False

    max_price = alert.get("max_price")
    min_price = alert.get("min_price")
    if max_price is not None and float(price) > float(max_price):
        return False
    if min_price is not None and float(price) < float(min_price):
        return False

    # Usa o título limpo + loja (evita falsos positivos com rodapés/hashtags de grupos)
    searchable = normalize_text(f"{offer.get('title', '')} {offer.get('store', '')}")
    if not searchable:
        return False
    searchable_tokens = set(searchable.split())

    raw_keywords = build_effective_keywords(alert.get("name") or "", alert.get("keywords") or "")
    if not raw_keywords:
        return False

    # Extrai termos negativos globais (-termo)
    negative_terms: list[str] = []
    positive_groups: list[list[str]] = []

    for part in raw_keywords.split(","):
        group_tokens: list[str] = []
        for raw_word in part.strip().split():
            if raw_word.startswith("-") and len(raw_word) > 1:
                neg = normalize_text(raw_word[1:])
                if neg:
                    negative_terms.append(neg)
            else:
                norm = normalize_text(raw_word)
                if norm:
                    group_tokens.extend(norm.split())
        if group_tokens:
            positive_groups.append(group_tokens)

    for neg in negative_terms:
        if _token_in_text(neg, searchable, searchable_tokens):
            return False

    if not positive_groups:
        return False

    for group in positive_groups:
        if all(_token_in_text(tok, searchable, searchable_tokens) for tok in group):
            return True

    return False


class OfferProcessor:
    def __init__(self, db: Database, on_match: NotifyCallback | None = None) -> None:
        self.db = db
        self.on_match = on_match

    async def process_offer(self, offer_input: OfferInput, notify: bool = True) -> tuple[dict[str, Any], int]:
        """Salva oferta e dispara alertas compatíveis. Retorna (oferta, qtd_novos_matches)."""
        saved_offer, is_new = await self.db.save_offer(offer_input)
        alerts = await self.db.list_all_active_alerts()
        matched_count = 0

        for alert in alerts:
            if not offer_matches_alert(saved_offer, alert):
                continue

            is_new_match = await self.db.record_match(
                alert_id=alert["id"],
                offer_id=saved_offer["id"],
                user_id=alert["user_id"],
            )
            if not is_new_match:
                continue

            matched_count += 1
            if notify and self.on_match is not None:
                try:
                    await self.on_match(alert, saved_offer)
                except Exception as exc:
                    logger.warning(
                        "Falha ao notificar user=%s alert=%s: %s",
                        alert["user_id"],
                        alert["id"],
                        exc,
                    )

        if is_new:
            logger.debug(
                "Nova oferta [%s]: %s | R$ %s | matches=%d",
                saved_offer["source_name"],
                saved_offer["title"],
                saved_offer["price"],
                matched_count,
            )
        return saved_offer, matched_count

    async def process_batch(
        self,
        offers: list[OfferInput],
        notify: bool = True,
    ) -> dict[str, int]:
        saved_new = 0
        matches = 0
        for item in offers:
            saved_offer, is_new = await self.db.save_offer(item)
            if is_new:
                saved_new += 1
            matched = await self._match_saved_offer(saved_offer, notify=notify)
            matches += matched
        return {"total": len(offers), "new_offers": saved_new, "matches": matches}

    async def _match_saved_offer(self, saved_offer: dict[str, Any], notify: bool = True) -> int:
        alerts = await self.db.list_all_active_alerts()
        matched_count = 0
        for alert in alerts:
            if not offer_matches_alert(saved_offer, alert):
                continue

            is_new_match = await self.db.record_match(
                alert_id=alert["id"],
                offer_id=saved_offer["id"],
                user_id=alert["user_id"],
            )
            if not is_new_match:
                continue

            matched_count += 1
            if notify and self.on_match is not None:
                try:
                    await self.on_match(alert, saved_offer)
                except Exception as exc:
                    logger.warning(
                        "Falha ao notificar user=%s alert=%s: %s",
                        alert["user_id"],
                        alert["id"],
                        exc,
                    )
        return matched_count

    async def backfill_alert(self, alert: dict[str, Any], hours: int = 48) -> int:
        """Ao criar um alerta novo, verifica ofertas das últimas 48h já no banco sem gerar spam."""
        recent = await self.db.get_recent_offers(hours=hours, limit=250)
        count = 0
        for offer in recent:
            if offer_matches_alert(offer, alert):
                if await self.db.record_match(alert["id"], offer["id"], alert["user_id"]):
                    count += 1
        return count
