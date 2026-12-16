from __future__ import annotations

import hashlib
import hmac
import json
import time
from pathlib import Path
from urllib.parse import urlencode

import httpx
import pytest

from app.bot import parse_price_range
from app.categories import classify_offer
from app.collectors.telegram_public import normalize_channel_username, parse_public_channel_html
from app.collectors.web_scrapers import (
    parse_gatry_html,
    parse_next_data_offers,
    parse_rss_xml,
)
from app.config import Settings
from app.database import Database
from app.matcher import OfferProcessor, build_effective_keywords, offer_matches_alert
from app.parser import (
    OfferInput,
    detect_store,
    extract_best_price,
    parse_brl_price,
    parse_telegram_message,
)
from app.url_resolver import clean_product_url, unwrap_affiliate_query
from app.webapp import create_web_app, verify_telegram_init_data


def test_category_classification() -> None:
    assert classify_offer("Fralda Pampers Confort Sec XG 70un", "Amazon") == "bebe"
    assert classify_offer("Air Fryer Mondial 5L", "Magalu") == "casa"
    assert classify_offer("SSD Kingston NV2 1TB NVMe", "KaBuM!") == "tecnologia"
    assert classify_offer("Ração Golden Fórmula Cães 15kg", "Petlove") == "pet"
    assert classify_offer("PlayStation 5 Slim + Controle DualSense", "Amazon") == "games"


def test_clean_product_url_strips_affiliate_and_tracking() -> None:
    amazon_dirty = (
        "https://www.amazon.com.br/Fralda-Pampers-XG/dp/B07F1X1K8W/ref=pd_vtp_1"
        "?tag=afiliado-20&utm_source=telegram&pd_rd_w=xyz&psc=1"
    )
    assert clean_product_url(amazon_dirty) == "https://www.amazon.com.br/dp/B07F1X1K8W"

    carrefour_dirty = (
        "https://mercado.carrefour.com.br/produto/azeite-500ml"
        "?utm_source=google&gclid=ABC123&gad_source=1"
    )
    assert clean_product_url(carrefour_dirty) == "https://mercado.carrefour.com.br/produto/azeite-500ml"

    awin_wrapped = (
        "https://www.awin1.com/cread.php?awinmid=17729&awinaffid=12345"
        "&ued=https%3A%2F%2Fwww.kabum.com.br%2Fproduto%2F999%3Futm_source%3Dawin"
    )
    assert unwrap_affiliate_query(awin_wrapped).startswith("https://www.kabum.com.br/produto/999")
    assert clean_product_url(awin_wrapped) == "https://www.kabum.com.br/produto/999"


def test_telegram_hashtag_header_and_unit_price_ignored() -> None:
    msg = (
        "#Fraldas@OfertasDosPequenos\n"
        "➡️ Fralda Pampers Recém Nascido RN+ 36 Unidades\n\n"
        "✅ Preço: R$42,91 (R$1,19 / Tira)\n"
        "Marque recorrência, só cancelar depois\n"
        "🛒 https://www.amazon.com.br/dp/B0TEST1234"
    )
    offer = parse_telegram_message(msg, source_name="TG: @OfertasDosPequenos")
    assert offer is not None
    assert offer.title == "Fralda Pampers Recém Nascido RN+ 36 Unidades"
    assert offer.price == 42.91
    assert offer.store == "Amazon"


def test_complementary_keywords_combine_with_product_name() -> None:
    assert build_effective_keywords("Fralda Pampers", "xg") == "Fralda Pampers xg"
    assert build_effective_keywords("Fralda Pampers", "-pants") == "Fralda Pampers -pants"
    assert build_effective_keywords("Fralda Pampers XG", "pampers xg, pampers xxg") == "pampers xg, pampers xxg"

    alert = {
        "name": "Fralda Pampers",
        "keywords": "xg",
        "min_price": None,
        "max_price": 250.0,
    }
    wrong_brand = {
        "title": "Fralda Personal Baby Protect e Sec XG Mega 28 Unidades",
        "price": 29.65,
        "store": "Amazon",
    }
    right_brand = {
        "title": "Fralda Pampers Confort Sec XG 70 Unidades",
        "price": 89.90,
        "store": "Amazon",
    }
    assert offer_matches_alert(wrong_brand, alert) is False
    assert offer_matches_alert(right_brand, alert) is True


def test_price_extraction_ignores_installments_and_old_price() -> None:
    msg = (
        "🔥 Fralda Pampers Confort Sec XG 70 unidades\n"
        "De R$ 119,90\n"
        "Por R$ 55,71 no PIX\n"
        "Ou em até 10x de R$ 6,50 sem juros\n"
        "Frete R$ 12,00\n"
        "https://mercadolivre.com.br/p/MLB12345"
    )
    assert extract_best_price(msg) == 55.71
    offer = parse_telegram_message(msg, source_name="TG: Grupo Teste")
    assert offer is not None
    assert offer.price == 55.71
    assert offer.store == "Mercado Livre"
    assert "Pampers" in offer.title
    assert offer.url == "https://mercadolivre.com.br/p/MLB12345"


def test_parse_brl_and_price_range() -> None:
    assert parse_brl_price("R$ 1.299,90") == 1299.90
    assert parse_brl_price("210") == 210.0
    assert parse_price_range("210") == (None, 210.0)
    assert parse_price_range("50-210") == (50.0, 210.0)
    assert parse_price_range("210 a 50") == (50.0, 210.0)
    assert detect_store("https://amzn.to/abc123", "") == "Amazon"


def test_matcher_keywords_synonyms_exclusions_and_range() -> None:
    alert = {
        "name": "Fralda Pampers XG",
        "keywords": "pampers xg, pampers xxg -pants",
        "min_price": 40.0,
        "max_price": 210.0,
    }
    good = {"title": "Fralda Pampers Confort Sec XG 70un", "price": 55.71, "store": "Mercado Livre"}
    excluded = {"title": "Fralda Pampers Pants XG 70un", "price": 59.90, "store": "Amazon"}
    too_cheap = {"title": "Amostra Pampers XG", "price": 15.0, "store": "Shopee"}
    too_expensive = {"title": "Kit 4x Fralda Pampers XG", "price": 260.0, "store": "Amazon"}
    wrong_size = {"title": "Fralda Pampers M 70un", "price": 55.0, "store": "Amazon"}

    assert offer_matches_alert(good, alert) is True
    assert offer_matches_alert(excluded, alert) is False
    assert offer_matches_alert(too_cheap, alert) is False
    assert offer_matches_alert(too_expensive, alert) is False
    assert offer_matches_alert(wrong_size, alert) is False


def test_web_parsers() -> None:
    gatry_html = """
    <article class="promotions">
      <h3><a href="/promocao/1">Aptanutri Profutura 3 800g</a></h3>
      <span class="price">R$ 64,10</span>
      <a href="https://www.amazon.com.br/dp/B001">Ir para loja</a>
    </article>
    """
    gatry_offers = parse_gatry_html(gatry_html)
    assert len(gatry_offers) == 1
    assert gatry_offers[0].price == 64.10
    assert gatry_offers[0].store == "Amazon"

    next_payload = {
        "props": {
            "pageProps": {
                "offers": [
                    {
                        "title": "SSD Kingston NV2 1TB NVMe",
                        "price": 349.9,
                        "sourceUrl": "https://www.kabum.com.br/produto/123",
                        "store": {"name": "KaBuM!"},
                    }
                ]
            }
        }
    }
    next_html = f'<script id="__NEXT_DATA__">{json.dumps(next_payload)}</script>'
    next_offers = parse_next_data_offers(next_html, "Pelando", "https://www.pelando.com.br/")
    assert len(next_offers) == 1
    assert next_offers[0].store == "KaBuM!"
    assert next_offers[0].price == 349.9

    rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>Air Fryer Mondial 5L - R$ 289,90</title>
        <link>https://www.magazineluiza.com.br/air-fryer</link>
        <description>Menor preço na Magalu por R$ 289,90</description>
      </item>
    </channel></rss>
    """
    rss_offers = parse_rss_xml(rss_xml, "RSS Teste")
    assert len(rss_offers) == 1
    assert rss_offers[0].price == 289.90
    assert rss_offers[0].store == "Magalu"

    assert normalize_channel_username("https://t.me/s/OfertasDosPequenos") == "OfertasDosPequenos"
    assert normalize_channel_username("@nerdofertas") == "nerdofertas"

    tg_pub_html = """
    <div class="tgme_channel_info_header_title">Ofertas Teste</div>
    <div class="tgme_widget_message_wrap">
      <div class="tgme_widget_message" data-post="nerdofertas/999">
        <div class="tgme_widget_message_text">
          Fralda Pampers Confort Sec XG 70un<br/>
          Por R$ 58,90 no PIX<br/>
          <a href="https://www.amazon.com.br/dp/B07F1X1K8W?tag=teste-20">Compre aqui</a>
        </div>
      </div>
    </div>
    """
    ch_title, pub_offers = parse_public_channel_html(tg_pub_html, "nerdofertas")
    assert ch_title == "Ofertas Teste"
    assert len(pub_offers) == 1
    assert pub_offers[0].price == 58.90
    assert pub_offers[0].store == "Amazon"


def _make_init_data(token: str, user_id: int, auth_date: int | None = None) -> str:
    user_json = json.dumps({"id": user_id, "first_name": f"User{user_id}", "username": f"u{user_id}"})
    pairs = {
        "auth_date": str(auth_date if auth_date is not None else int(time.time())),
        "query_id": "AAE123",
        "user": user_json,
    }
    data_check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    signature = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    pairs["hash"] = signature
    return urlencode(pairs)


def test_verify_telegram_init_data() -> None:
    token = "123456:TEST_BOT_TOKEN"
    init_data = _make_init_data(token, user_id=999888)

    parsed = verify_telegram_init_data(init_data, token)
    assert parsed is not None
    assert parsed["id"] == 999888
    assert verify_telegram_init_data(init_data, "123456:WRONG_TOKEN") is None

    # initData expirado (> 24h) deve ser rejeitado
    expired_init = _make_init_data(token, user_id=999888, auth_date=int(time.time()) - 90000)
    assert verify_telegram_init_data(expired_init, token) is None


@pytest.mark.asyncio
async def test_database_and_processor_flow(tmp_path: Path) -> None:
    db = Database(tmp_path / "test.db")
    await db.connect()
    try:
        notified: list[tuple[dict, dict]] = []

        async def on_match(alert, offer):
            notified.append((alert, offer))

        processor = OfferProcessor(db=db, on_match=on_match)

        alert = await db.create_alert(
            user_id=777,
            name="Fralda Pampers XG",
            keywords="pampers xg",
            min_price=30.0,
            max_price=210.0,
        )

        o1 = OfferInput(
            title="Fralda Pampers Confort Sec XG 70un",
            price=89.90,
            store="Amazon",
            url="https://amazon.com.br/dp/1",
            source_type="web",
            source_name="Gatry",
        )
        o2 = OfferInput(
            title="Fralda Pampers Supersec XG 52un",
            price=55.71,
            store="Mercado Livre",
            url="https://mercadolivre.com.br/p/2",
            source_type="telegram",
            source_name="TG: Ofertas",
        )

        await processor.process_offer(o1, notify=True)
        await processor.process_offer(o2, notify=True)
        # Reprocessar oferta repetida não pode notificar de novo
        await processor.process_offer(o2, notify=True)

        assert len(notified) == 2

        enriched = await db.get_alert(alert["id"], user_id=777)
        assert enriched is not None
        assert enriched["match_count"] == 2
        assert enriched["best_week_offer"]["price"] == 55.71
        assert enriched["best_week_offer"]["store"] == "Mercado Livre"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_webapp_api_crud(tmp_path: Path) -> None:
    db = Database(tmp_path / "api.db")
    await db.connect()
    try:
        settings = Settings(
            bot_token="123:ABC",
            allow_local_preview=True,
            local_preview_user_id=555,
            enable_web_scrapers=False,
        )
        processor = OfferProcessor(db=db)
        await processor.process_offer(
            OfferInput(
                title="Aptanutri Profutura 3 800g",
                price=64.10,
                store="Amazon",
                url="https://amazon.com.br/dp/apta",
                source_type="web",
                source_name="Gatry",
            ),
            notify=False,
        )

        api = create_web_app(settings=settings, db=db, processor=processor)
        transport = httpx.ASGITransport(app=api)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r_create = await client.post(
                "/api/alerts",
                json={
                    "name": "Aptanutri Profutura 3",
                    "keywords": "aptanutri profutura",
                    "max_price": 70.0,
                },
            )
            assert r_create.status_code == 200
            body = r_create.json()
            assert body["backfilled"] == 1
            alert_id = body["alert"]["id"]
            assert body["alert"]["best_week_offer"]["price"] == 64.10

            r_list = await client.get("/api/alerts")
            assert r_list.status_code == 200
            assert r_list.json()["count"] == 1

            r_patch = await client.patch(
                f"/api/alerts/{alert_id}",
                json={"min_price": 40.0, "max_price": 68.0},
            )
            assert r_patch.status_code == 200
            assert r_patch.json()["alert"]["max_price"] == 68.0

            r_offers = await client.get(f"/api/alerts/{alert_id}/offers")
            assert r_offers.status_code == 200
            assert len(r_offers.json()["offers"]) == 1

            r_deals = await client.get("/api/deals?q=aptanutri")
            assert r_deals.status_code == 200
            assert r_deals.json()["count"] == 1

            # Salva interesse apenas em "tecnologia" -> Aptanutri (bebe) não aparece no pré-filtro
            r_int = await client.put("/api/interests", json={"categories": ["tecnologia"]})
            assert r_int.status_code == 200
            assert r_int.json()["interests"] == ["tecnologia"]

            r_filtered = await client.get("/api/deals")
            assert r_filtered.status_code == 200
            assert r_filtered.json()["count"] == 0

            # Adiciona "bebe" -> agora Aptanutri aparece no pré-filtro
            r_int2 = await client.put("/api/interests", json={"categories": ["bebe", "tecnologia"]})
            assert r_int2.status_code == 200
            r_filtered2 = await client.get("/api/deals")
            assert r_filtered2.status_code == 200
            assert r_filtered2.json()["count"] == 1

            r_index = await client.get("/")
            assert r_index.status_code == 200
            assert "PromoRobot" in r_index.text

            r_del = await client.delete(f"/api/alerts/{alert_id}")
            assert r_del.status_code == 200
            assert r_del.json()["deleted"] is True
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_public_mode_security_isolation_and_limits(tmp_path: Path) -> None:
    db = Database(tmp_path / "public.db")
    await db.connect()
    try:
        token = "999999:PUBLIC_TEST_TOKEN"
        settings = Settings(
            bot_token=token,
            allow_local_preview=True,
            max_alerts_per_user=1,
            enable_web_scrapers=False,
        )
        api = create_web_app(settings=settings, db=db, processor=OfferProcessor(db=db))
        transport = httpx.ASGITransport(app=api)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1) Acesso via proxy/túnel sem initData é bloqueado mesmo se allow_local_preview=True
            r_unauth = await client.get("/api/alerts", headers={"X-Forwarded-For": "203.0.113.10"})
            assert r_unauth.status_code == 401

            # 2) Usuário A cria 1 alerta; tentar criar o 2º respeita max_alerts_per_user=1
            h_a = {"X-Telegram-Init-Data": _make_init_data(token, user_id=101)}
            h_b = {"X-Telegram-Init-Data": _make_init_data(token, user_id=202)}

            r1 = await client.post("/api/alerts", headers=h_a, json={"name": "Kindle", "max_price": 450})
            assert r1.status_code == 200
            alert_a_id = r1.json()["alert"]["id"]

            r2 = await client.post("/api/alerts", headers=h_a, json={"name": "Air Fryer", "max_price": 300})
            assert r2.status_code == 400

            # 3) Isolamento multiusuário: Usuário B não vê e não pode deletar o alerta do Usuário A
            rb_list = await client.get("/api/alerts", headers=h_b)
            assert rb_list.status_code == 200
            assert rb_list.json()["count"] == 0

            rb_del = await client.delete(f"/api/alerts/{alert_a_id}", headers=h_b)
            assert rb_del.status_code == 404
    finally:
        await db.close()
