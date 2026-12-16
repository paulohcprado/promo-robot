from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
from typing import Any
from urllib.parse import parse_qsl

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.categories import get_category_meta, list_selectable_categories
from app.collectors.telegram_listener import TelegramChannelListener
from app.collectors.telegram_public import TelegramPublicChannelCollector
from app.collectors.web_scrapers import WebScraperManager
from app.config import BASE_DIR, Settings
from app.database import Database
from app.matcher import OfferProcessor, ScrapeCoordinator, build_effective_keywords

logger = logging.getLogger(__name__)


class AlertCreatePayload(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    keywords: str = Field("", max_length=200)
    min_price: float | None = Field(None, ge=0)
    max_price: float = Field(..., gt=0)


class AlertUpdatePayload(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=120)
    keywords: str | None = Field(None, max_length=200)
    min_price: float | None = Field(None, ge=0)
    max_price: float | None = Field(None, gt=0)
    clear_min_price: bool = False


class InterestsUpdatePayload(BaseModel):
    categories: list[str] = Field(default_factory=list)


def verify_telegram_init_data(
    init_data: str,
    bot_token: str,
    max_age_seconds: int = 86400,
) -> dict[str, Any] | None:
    """Valida assinatura HMAC-SHA256 oficial e validade temporal do Telegram WebApp initData."""
    if not init_data or not bot_token:
        return None
    try:
        pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    except Exception:
        return None

    received_hash = pairs.pop("hash", None)
    if not received_hash:
        return None

    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    expected_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()

    if not hmac.compare_digest(expected_hash, received_hash):
        return None

    if max_age_seconds > 0 and "auth_date" in pairs:
        try:
            auth_ts = int(pairs["auth_date"])
            if abs(time.time() - auth_ts) > max_age_seconds:
                return None
        except ValueError:
            return None

    user_raw = pairs.get("user")
    if not user_raw:
        return None
    try:
        user_obj = json.loads(user_raw)
        if not isinstance(user_obj, dict) or "id" not in user_obj:
            return None
        return user_obj
    except json.JSONDecodeError:
        return None


def _is_direct_local_request(request: Request) -> bool:
    """Garante que o modo preview local só funcione em acesso direto de localhost (nunca via túnel público)."""
    proxy_headers = ("x-forwarded-for", "cf-connecting-ip", "x-real-ip", "x-forwarded-host")
    if any(request.headers.get(h) for h in proxy_headers):
        return False
    client_host = request.client.host if request.client else ""
    return client_host in {"127.0.0.1", "::1", "localhost", "testclient"}


def create_web_app(
    settings: Settings,
    db: Database,
    processor: OfferProcessor,
    web_scraper: WebScraperManager | None = None,
    tg_public: TelegramPublicChannelCollector | None = None,
    tg_listener: TelegramChannelListener | None = None,
    scrape_coordinator: ScrapeCoordinator | None = None,
) -> FastAPI:
    api = FastAPI(title="PromoRobot Mini App", version="1.0.0")
    web_dir = BASE_DIR / "web"
    coordinator = scrape_coordinator or ScrapeCoordinator(
        cooldown_seconds=settings.manual_scrape_cooldown_seconds
    )

    async def get_current_user(
        request: Request,
        x_telegram_init_data: str | None = Header(default=None),
    ) -> dict[str, Any]:
        if x_telegram_init_data:
            tg_user = verify_telegram_init_data(x_telegram_init_data, settings.bot_token)
            if tg_user is None:
                raise HTTPException(
                    status_code=401,
                    detail="Sessão do Telegram expirada ou inválida. Reabra o app pelo bot.",
                )
            uid = int(tg_user["id"])
            if not settings.is_user_allowed(uid):
                raise HTTPException(status_code=403, detail="Usuário não autorizado.")
            await db.upsert_user(
                telegram_id=uid,
                username=tg_user.get("username", ""),
                first_name=tg_user.get("first_name", ""),
            )
            return {
                "id": uid,
                "first_name": tg_user.get("first_name", ""),
                "username": tg_user.get("username", ""),
                "mode": "telegram",
            }

        if settings.allow_local_preview and _is_direct_local_request(request):
            uid = settings.local_preview_user_id
            await db.upsert_user(telegram_id=uid, username="local", first_name="Modo Local")
            return {
                "id": uid,
                "first_name": "Modo Local",
                "username": "local",
                "mode": "preview",
            }

        raise HTTPException(status_code=401, detail="Abra este app pelo botão dentro do Telegram.")

    @api.get("/api/health")
    async def health() -> dict[str, Any]:
        return {"status": "ok"}

    @api.get("/api/me")
    async def api_me(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        stats = await db.get_stats(user_id=user["id"])
        sources: list[dict[str, Any]] = []
        if web_scraper:
            for st in web_scraper.statuses.values():
                sources.append(
                    {
                        "name": st.name,
                        "type": "web",
                        "last_run": st.last_run,
                        "last_count": st.last_count,
                        "last_error": "indisponível" if st.last_error else "",
                    }
                )
        if tg_public and settings.enable_telegram_public_channels:
            ok_cnt = sum(1 for s in tg_public.statuses.values() if not s.last_error)
            tot_cnt = sum(s.last_count for s in tg_public.statuses.values())
            sources.append(
                {
                    "name": f"Canais do Telegram ({len(tg_public.channels)})",
                    "type": "web",
                    "last_count": tot_cnt,
                    "last_error": "" if ok_cnt or not tg_public.statuses else "sem resposta",
                }
            )
        if tg_listener and settings.enable_telegram_listener:
            sources.append(
                {
                    "name": "Grupos monitorados",
                    "type": "telegram",
                    "connected": tg_listener.is_running,
                    "channels": [f"{len(tg_listener.connected_channels)} grupo(s)"],
                    "last_error": "desconectado" if not tg_listener.is_running else "",
                }
            )
        interests = await db.get_user_interests(user["id"])
        return {
            "user": user,
            "stats": stats,
            "sources": sources,
            "interests": interests,
            "categories": list_selectable_categories(),
            "max_alerts": settings.max_alerts_per_user,
        }

    @api.get("/api/interests")
    async def api_get_interests(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        return {
            "interests": await db.get_user_interests(user["id"]),
            "categories": list_selectable_categories(),
        }

    @api.put("/api/interests")
    async def api_set_interests(
        payload: InterestsUpdatePayload,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        saved = await db.set_user_interests(user["id"], payload.categories)
        return {"interests": saved}

    @api.get("/api/alerts")
    async def api_list_alerts(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        alerts = await db.list_alerts(user["id"])
        return {
            "alerts": alerts,
            "count": len(alerts),
            "max_alerts": settings.max_alerts_per_user,
        }

    @api.post("/api/alerts")
    async def api_create_alert(
        payload: AlertCreatePayload,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if settings.max_alerts_per_user > 0:
            current_count = await db.count_active_alerts(user["id"])
            if current_count >= settings.max_alerts_per_user:
                raise HTTPException(
                    status_code=400,
                    detail=f"Você atingiu o limite de {settings.max_alerts_per_user} alertas ativos. Remova algum para criar outro.",
                )
        if payload.min_price is not None and payload.min_price > payload.max_price:
            raise HTTPException(
                status_code=400,
                detail="O preço mínimo não pode ser maior que o preço máximo.",
            )
        effective_kw = build_effective_keywords(payload.name, payload.keywords)
        alert = await db.create_alert(
            user_id=user["id"],
            name=payload.name,
            keywords=effective_kw,
            min_price=payload.min_price,
            max_price=payload.max_price,
        )
        backfilled = await processor.backfill_alert(alert)
        refreshed = await db.get_alert(alert["id"], user_id=user["id"])
        return {"alert": refreshed or alert, "backfilled": backfilled}

    @api.patch("/api/alerts/{alert_id}")
    async def api_update_alert(
        alert_id: int,
        payload: AlertUpdatePayload,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        existing = await db.get_alert(alert_id, user_id=user["id"])
        if not existing:
            raise HTTPException(status_code=404, detail="Alerta não encontrado.")

        eff_max = payload.max_price if payload.max_price is not None else existing["max_price"]
        eff_min = None if payload.clear_min_price else (
            payload.min_price if payload.min_price is not None else existing["min_price"]
        )
        if eff_min is not None and eff_min > eff_max:
            raise HTTPException(
                status_code=400,
                detail="O preço mínimo não pode ser maior que o preço máximo.",
            )

        eff_name = payload.name if payload.name is not None else existing["name"]
        eff_kw = (
            build_effective_keywords(eff_name, payload.keywords)
            if payload.keywords is not None
            else None
        )
        updated = await db.update_alert(
            alert_id=alert_id,
            user_id=user["id"],
            name=payload.name,
            keywords=eff_kw,
            min_price=payload.min_price,
            max_price=payload.max_price,
            clear_min_price=payload.clear_min_price,
        )
        return {"alert": updated}

    @api.delete("/api/alerts/{alert_id}")
    async def api_delete_alert(
        alert_id: int,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        ok = await db.delete_alert(alert_id, user_id=user["id"])
        if not ok:
            raise HTTPException(status_code=404, detail="Alerta não encontrado.")
        return {"deleted": True}

    @api.get("/api/alerts/{alert_id}/offers")
    async def api_alert_offers(
        alert_id: int,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        alert = await db.get_alert(alert_id, user_id=user["id"])
        if not alert:
            raise HTTPException(status_code=404, detail="Alerta não encontrado.")
        offers = await db.get_alert_offers(alert_id, user_id=user["id"], limit=50)
        return {"alert": alert, "offers": offers}

    @api.get("/api/deals")
    async def api_deals(
        q: str = Query(default="", max_length=100),
        hours: int = Query(default=48, ge=1, le=168),
        category: str = Query(default="", max_length=40),
        use_interests: bool = Query(default=True),
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        user_interests = await db.get_user_interests(user["id"])
        filter_cats: list[str] | None = None
        if category and category != "all":
            if category == "interests":
                filter_cats = user_interests or None
            else:
                filter_cats = [category]
        elif not category and use_interests and user_interests:
            filter_cats = user_interests

        offers = await db.get_recent_offers(hours=hours, limit=80, query=q, categories=filter_cats)
        for o in offers:
            meta = get_category_meta(o.get("category"))
            o["category_label"] = meta.display
        return {
            "offers": offers,
            "count": len(offers),
            "applied_categories": filter_cats or [],
            "user_interests": user_interests,
        }

    @api.post("/api/scrape")
    async def api_force_scrape(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        summary = await coordinator.run_manual(
            web_scraper=web_scraper,
            tg_public=tg_public,
            enable_web=settings.enable_web_scrapers,
            enable_tg_public=settings.enable_telegram_public_channels,
        )
        return {"summary": summary}

    if web_dir.exists():
        api.mount("/static", StaticFiles(directory=str(web_dir)), name="static")

        @api.get("/")
        async def serve_index() -> FileResponse:
            return FileResponse(str(web_dir / "index.html"))

    return api
