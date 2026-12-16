from __future__ import annotations

import html
import logging
import re
from datetime import datetime
from typing import Any

from telegram import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    MenuButtonWebApp,
    Update,
    WebAppInfo,
)
from telegram.constants import ParseMode
from telegram.error import Forbidden
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

from app.categories import CATEGORIES, get_category_meta
from app.collectors.telegram_listener import TelegramChannelListener
from app.collectors.telegram_public import TelegramPublicChannelCollector
from app.collectors.web_scrapers import WebScraperManager
from app.config import Settings
from app.database import Database
from app.matcher import OfferProcessor, ScrapeCoordinator, build_effective_keywords
from app.parser import format_brl, parse_brl_price

logger = logging.getLogger(__name__)

# Estados do fluxo conversacional /criaalerta
ASK_PRODUCT, ASK_PRICE, ASK_KEYWORDS = range(3)
# Estado do fluxo de edição rápida de preço via botão inline
ASK_NEW_PRICE = 10


def parse_price_range(raw: str) -> tuple[float | None, float | None]:
    """
    Interpreta entrada de preço ou faixa de preço:
      - "210" ou "R$ 210,00" -> (None, 210.0)
      - "50-210" ou "50 a 210" ou "50 até 210" -> (50.0, 210.0)
    """
    cleaned = raw.strip()
    range_match = re.split(r"\s*(?:-|–|a|at[eé])\s*", cleaned, maxsplit=1, flags=re.IGNORECASE)
    if len(range_match) == 2:
        p1 = parse_brl_price(range_match[0])
        p2 = parse_brl_price(range_match[1])
        if p1 is not None and p2 is not None:
            return (min(p1, p2), max(p1, p2))
    single = parse_brl_price(cleaned)
    if single is not None:
        return (None, single)
    return (None, None)


def format_price_target(alert: dict[str, Any]) -> str:
    min_p = alert.get("min_price")
    max_p = alert.get("max_price")
    if min_p is not None and max_p is not None:
        return f"{format_brl(min_p)} até {format_brl(max_p)}"
    return f"até {format_brl(max_p)}"


def format_short_date(iso_str: str | None) -> str:
    if not iso_str:
        return ""
    try:
        dt = datetime.fromisoformat(iso_str)
        return dt.strftime("%d/%m")
    except ValueError:
        return ""


class PromoTelegramBot:
    def __init__(
        self,
        settings: Settings,
        db: Database,
        processor: OfferProcessor,
        web_scraper: WebScraperManager | None = None,
        tg_public: TelegramPublicChannelCollector | None = None,
        tg_listener: TelegramChannelListener | None = None,
        scrape_coordinator: ScrapeCoordinator | None = None,
    ) -> None:
        self.settings = settings
        self.db = db
        self.processor = processor
        self.web_scraper = web_scraper
        self.tg_public = tg_public
        self.tg_listener = tg_listener
        self.scrape_coordinator = scrape_coordinator or ScrapeCoordinator(
            cooldown_seconds=settings.manual_scrape_cooldown_seconds
        )
        self.application: Application | None = None

    def _is_allowed(self, update: Update) -> bool:
        user = update.effective_user
        if user is None:
            return False
        return self.settings.is_user_allowed(user.id)

    async def _ensure_user(self, update: Update) -> int | None:
        user = update.effective_user
        if user is None:
            return None
        if not self.settings.is_user_allowed(user.id):
            if update.effective_message:
                await update.effective_message.reply_text(
                    "Este bot está configurado para uso privado."
                )
            return None
        await self.db.upsert_user(
            telegram_id=user.id,
            username=user.username or "",
            first_name=user.first_name or "",
        )
        return user.id

    def _main_keyboard(self) -> InlineKeyboardMarkup:
        rows: list[list[InlineKeyboardButton]] = []
        if self.settings.has_https_webapp:
            rows.append(
                [
                    InlineKeyboardButton(
                        text="📱 Abrir PromoRobot",
                        web_app=WebAppInfo(url=self.settings.webapp_url),
                    )
                ]
            )
        rows.append(
            [
                InlineKeyboardButton("🔔 Meus alertas", callback_data="menu:list"),
                InlineKeyboardButton("🔥 Achadinhos", callback_data="menu:deals"),
            ]
        )
        rows.append(
            [
                InlineKeyboardButton("🎯 Meus interesses", callback_data="menu:interests"),
                InlineKeyboardButton("🔍 Buscar agora", callback_data="menu:scrape"),
            ]
        )
        rows.append([InlineKeyboardButton("ℹ️ Ajuda", callback_data="menu:help")])
        return InlineKeyboardMarkup(rows)

    def build(self) -> Application:
        app = (
            Application.builder()
            .token(self.settings.bot_token)
            .connect_timeout(20.0)
            .read_timeout(20.0)
            .write_timeout(20.0)
            .build()
        )

        create_conv = ConversationHandler(
            entry_points=[CommandHandler("criaalerta", self.cmd_create_alert)],
            states={
                ASK_PRODUCT: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.conv_receive_product)],
                ASK_PRICE: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.conv_receive_price)],
                ASK_KEYWORDS: [
                    CallbackQueryHandler(self.conv_skip_keywords, pattern=r"^conv:use_default_kw$"),
                    MessageHandler(filters.TEXT & ~filters.COMMAND, self.conv_receive_keywords),
                ],
            },
            fallbacks=[CommandHandler("cancelar", self.cmd_cancel)],
            per_message=False,
        )

        edit_price_conv = ConversationHandler(
            entry_points=[CallbackQueryHandler(self.cb_start_edit_price, pattern=r"^alert:edit:\d+$")],
            states={
                ASK_NEW_PRICE: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, self.conv_receive_new_price)
                ],
            },
            fallbacks=[CommandHandler("cancelar", self.cmd_cancel)],
            per_message=False,
        )

        app.add_handler(CommandHandler("start", self.cmd_start))
        app.add_handler(create_conv)
        app.add_handler(edit_price_conv)
        app.add_handler(CommandHandler("listaalertas", self.cmd_list_alerts))
        app.add_handler(CommandHandler("removealerta", self.cmd_remove_alert))
        app.add_handler(CommandHandler("oqueperdi", self.cmd_what_i_missed))
        app.add_handler(CommandHandler("achadinhos", self.cmd_deals))
        app.add_handler(CommandHandler("interesses", self.cmd_interests))
        app.add_handler(CommandHandler("buscar", self.cmd_force_scrape))
        app.add_handler(CommandHandler("fontes", self.cmd_sources))
        app.add_handler(CommandHandler("ajuda", self.cmd_help))
        app.add_handler(CallbackQueryHandler(self.cb_router))

        self.application = app
        return app

    async def start(self) -> None:
        if not self.settings.has_valid_bot_token:
            logger.warning(
                "BOT_TOKEN não configurado no .env. O bot do Telegram ficará pausado "
                "(o Mini App e a API local continuam disponíveis)."
            )
            return

        app = self.build()
        await app.initialize()

        # Registra menu de comandos '/' igual ao print
        await app.bot.set_my_commands(
            [
                BotCommand("criaalerta", "Criar novo alerta de produto e faixa de preço"),
                BotCommand("listaalertas", "Listar os alertas criados para sua conta"),
                BotCommand("removealerta", "Remover algum de seus alertas"),
                BotCommand("oqueperdi", "Ver ofertas das últimas 48h dos seus alertas"),
                BotCommand("achadinhos", "Ver promoções filtradas pelos seus interesses"),
                BotCommand("interesses", "Escolher categorias de interesse (bebês, casa, tech...)"),
                BotCommand("buscar", "Forçar uma busca agora nas fontes"),
                BotCommand("fontes", "Ver status das fontes monitoradas"),
                BotCommand("ajuda", "Obter ajuda e dicas de uso"),
            ]
        )

        # Configura botão azul do Mini App ao lado do campo de texto quando HTTPS estiver ativo
        if self.settings.has_https_webapp:
            try:
                await app.bot.set_chat_menu_button(
                    menu_button=MenuButtonWebApp(
                        text="Abrir PromoRobot",
                        web_app=WebAppInfo(url=self.settings.webapp_url),
                    )
                )
                logger.info("Botão do Mini App configurado para: %s", self.settings.webapp_url)
            except Exception as exc:
                logger.warning("Não foi possível configurar MenuButtonWebApp: %s", exc)

        await app.start()
        assert app.updater is not None
        await app.updater.start_polling(drop_pending_updates=True)
        me = await app.bot.get_me()
        logger.info("Bot do Telegram online: @%s", me.username)

    async def stop(self) -> None:
        if self.application is None:
            return
        try:
            if self.application.updater is not None:
                await self.application.updater.stop()
            await self.application.stop()
            await self.application.shutdown()
        finally:
            self.application = None

    async def notify_match(self, alert: dict[str, Any], offer: dict[str, Any]) -> None:
        """Envia alerta em tempo real para o usuário no Telegram."""
        if self.application is None:
            return

        title = html.escape(offer.get("title", "Oferta encontrada"))
        store = html.escape(offer.get("store", "Loja Online"))
        alert_name = html.escape(alert.get("name", ""))
        price_str = format_brl(offer.get("price"))
        target_str = format_price_target(alert)
        url = (offer.get("url") or "").strip()

        lines = [
            f"🔔 <b>{alert_name}</b>",
            "",
            f"<b>{title}</b>",
            f"💰 <b>{price_str}</b>  <i>(alvo: {target_str})</i>",
            f"🏪 {store}",
        ]

        buttons: list[list[InlineKeyboardButton]] = []
        if url.startswith("http"):
            buttons.append([InlineKeyboardButton("🛒 Ver produto", url=url)])
        if self.settings.has_https_webapp:
            buttons.append(
                [
                    InlineKeyboardButton(
                        "📱 Abrir PromoRobot",
                        web_app=WebAppInfo(url=self.settings.webapp_url),
                    )
                ]
            )

        try:
            await self.application.bot.send_message(
                chat_id=alert["user_id"],
                text="\n".join(lines),
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup(buttons) if buttons else None,
                disable_web_page_preview=False,
            )
        except Forbidden:
            # Usuário bloqueou o bot: desativa alertas dele para não ficar falhando em modo público
            deactivated = await self.db.set_user_alerts_active(alert["user_id"], False)
            logger.info(
                "Usuário %s bloqueou o bot; %d alerta(s) pausado(s).",
                alert["user_id"],
                deactivated,
            )

    # ------------------------------------------------------------------
    # Comandos do Bot
    # ------------------------------------------------------------------
    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user_id = await self._ensure_user(update)
        if user_id is None or not update.effective_message:
            return

        # Reativa alertas caso o usuário tenha voltado após bloquear o bot anteriormente
        await self.db.set_user_alerts_active(user_id, True)

        # Garante que o botão azul do Mini App neste chat aponte para a URL atual
        if self.settings.has_https_webapp and self.application is not None:
            try:
                await self.application.bot.set_chat_menu_button(
                    chat_id=user_id,
                    menu_button=MenuButtonWebApp(
                        text="Abrir PromoRobot",
                        web_app=WebAppInfo(url=self.settings.webapp_url),
                    ),
                )
            except Exception:
                pass

        webapp_note = (
            "\n\n📱 <b>Gerencie seus alertas pelo app</b>\n"
            "Toque em <b>Abrir PromoRobot</b> abaixo para criar alertas, alterar preços, "
            "ver os achadinhos das últimas 48h e a melhor oferta da semana."
            if self.settings.has_https_webapp
            else "\n\n💡 <b>Dica:</b> Use <code>/criaalerta</code> para cadastrar seu primeiro produto "
            "ou configure <code>WEBAPP_URL</code> (HTTPS) para abrir o painel visual direto aqui no Telegram."
        )

        text = (
            "👋 <b>Olá! Pronto para economizar com o PromoRobot?</b>\n\n"
            "Aqui você diz o produto que quer comprar e a sua faixa de preço. "
            "Eu faço o garimpo automaticamente em sites de promoções e canais do Telegram "
            "e te aviso só quando surgir uma oferta no valor que você quer pagar! 🔍"
            f"{webapp_note}\n\n"
            "<b>Comandos rápidos:</b>\n"
            "• <code>/criaalerta</code> — criar novo alerta\n"
            "• <code>/listaalertas</code> — ver e editar alertas\n"
            "• <code>/removealerta</code> — apagar alerta\n"
            "• <code>/oqueperdi</code> — ofertas das últimas 48h\n"
            "• <code>/achadinhos</code> — promoções pré-filtradas\n"
            "• <code>/interesses</code> — escolher temas (bebês, casa, tech...)"
        )
        await update.effective_message.reply_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=self._main_keyboard(),
        )

    async def cmd_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user_id = await self._ensure_user(update)
        if user_id is None or not update.effective_message:
            return

        text = (
            "ℹ️ <b>Como usar o PromoRobot</b>\n\n"
            "<b>1. Criar alerta passo a passo:</b>\n"
            "Envie <code>/criaalerta</code> e siga as perguntas.\n\n"
            "<b>2. Criar alerta em 1 linha (atalho):</b>\n"
            "• <code>/criaalerta Fralda Pampers XG | 210</code>\n"
            "• <code>/criaalerta Notebook i5 | 2000-3500</code>\n"
            "• <code>/criaalerta Aptanutri 3 | 70 | aptanutri profutura</code>\n\n"
            "<b>3. Dicas de palavras-chave:</b>\n"
            "• Use vírgula para sinônimos (OU): <code>pampers xg, pampers xxg</code>\n"
            "• Use hífen para excluir termo: <code>pampers xg -pants</code>\n"
            "• Faixa de preço evita acessórios baratos (ex: <code>1500-3200</code> para celular)\n\n"
            "<b>Comandos:</b>\n"
            "/criaalerta • /listaalertas • /removealerta • /oqueperdi • /achadinhos • /buscar • /fontes"
        )
        await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML)

    async def cmd_create_alert(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        user_id = await self._ensure_user(update)
        if user_id is None or not update.effective_message:
            return ConversationHandler.END

        if self.settings.max_alerts_per_user > 0:
            current_count = await self.db.count_active_alerts(user_id)
            if current_count >= self.settings.max_alerts_per_user:
                await update.effective_message.reply_text(
                    f"⚠️ Você atingiu o limite de <b>{self.settings.max_alerts_per_user}</b> alertas ativos.\n"
                    "Use /removealerta para apagar algum antes de criar um novo.",
                    parse_mode=ParseMode.HTML,
                )
                return ConversationHandler.END

        # Suporte a atalho rápido: /criaalerta Produto | 210 | palavras-chave
        if context.args:
            raw_args = " ".join(context.args)
            if "|" in raw_args:
                parts = [p.strip() for p in raw_args.split("|")]
                name = parts[0]
                min_p, max_p = parse_price_range(parts[1]) if len(parts) >= 2 else (None, None)
                keywords = build_effective_keywords(name, parts[2] if len(parts) >= 3 else "")
                if name and max_p is not None:
                    alert = await self.db.create_alert(
                        user_id=user_id,
                        name=name,
                        keywords=keywords,
                        min_price=min_p,
                        max_price=max_p,
                    )
                    backfilled = await self.processor.backfill_alert(alert)
                    extra = (
                        f"\n📋 Já encontrei <b>{backfilled}</b> oferta(s) compatível(is) nas últimas 48h! Use /oqueperdi."
                        if backfilled
                        else ""
                    )
                    await update.effective_message.reply_text(
                        f"✅ <b>Alerta criado!</b>\n\n"
                        f"📦 Produto: <b>{html.escape(alert['name'])}</b>\n"
                        f"💰 Faixa/Alvo: <b>{format_price_target(alert)}</b>\n"
                        f"🔑 Palavra-chave: <code>{html.escape(alert['keywords'])}</code>"
                        f"{extra}",
                        parse_mode=ParseMode.HTML,
                    )
                    return ConversationHandler.END

        await update.effective_message.reply_text(
            "📦 <b>Novo alerta de oferta</b>\n\n"
            "Qual é o <b>nome do produto</b> que você quer monitorar?\n"
            "<i>Exemplo: Fralda Pampers XG, Air Fryer 5L, SSD 1TB</i>\n\n"
            "Envie /cancelar se quiser desistir.",
            parse_mode=ParseMode.HTML,
        )
        return ASK_PRODUCT

    async def conv_receive_product(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        if not update.effective_message or not update.effective_message.text:
            return ASK_PRODUCT
        name = update.effective_message.text.strip()
        if len(name) < 2:
            await update.effective_message.reply_text("Digite um nome de produto válido (mínimo 2 letras).")
            return ASK_PRODUCT

        context.user_data["new_alert_name"] = name
        await update.effective_message.reply_text(
            f"💰 Certo! Para <b>{html.escape(name)}</b>, qual é o <b>preço máximo</b> ou a <b>faixa de preço</b>?\n\n"
            "Exemplos:\n"
            "• <code>210</code> (avisa até R$ 210,00)\n"
            "• <code>1500-3000</code> (avisa entre R$ 1.500 e R$ 3.000)",
            parse_mode=ParseMode.HTML,
        )
        return ASK_PRICE

    async def conv_receive_price(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        if not update.effective_message or not update.effective_message.text:
            return ASK_PRICE
        min_p, max_p = parse_price_range(update.effective_message.text)
        if max_p is None:
            await update.effective_message.reply_text(
                "Não entendi esse preço. Digite um número (ex: <code>210</code> ou <code>80-210</code>).",
                parse_mode=ParseMode.HTML,
            )
            return ASK_PRICE

        context.user_data["new_alert_min"] = min_p
        context.user_data["new_alert_max"] = max_p
        name = context.user_data.get("new_alert_name", "")

        kb = InlineKeyboardMarkup(
            [[InlineKeyboardButton(f"Usar apenas \"{name}\"", callback_data="conv:use_default_kw")]]
        )
        await update.effective_message.reply_text(
            f"🔑 Quer adicionar algum <b>detalhe extra</b> para <b>{html.escape(name)}</b>?\n"
            "<i>Exemplos: digite <code>xg</code> (vai buscar <code>"
            f"{html.escape(name)} xg</code>) ou <code>-pants</code> para excluir um tipo.</i>\n\n"
            "Ou clique no botão abaixo para usar apenas o nome do produto:",
            parse_mode=ParseMode.HTML,
            reply_markup=kb,
        )
        return ASK_KEYWORDS

    async def conv_skip_keywords(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        query = update.callback_query
        if query:
            await query.answer()
        name = context.user_data.get("new_alert_name", "")
        return await self._finish_create_alert(update, context, keywords=name)

    async def conv_receive_keywords(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        if not update.effective_message or not update.effective_message.text:
            return ASK_KEYWORDS
        keywords = update.effective_message.text.strip()
        return await self._finish_create_alert(update, context, keywords=keywords)

    async def _finish_create_alert(
        self,
        update: Update,
        context: ContextTypes.DEFAULT_TYPE,
        keywords: str,
    ) -> int:
        user_id = await self._ensure_user(update)
        if user_id is None:
            return ConversationHandler.END

        name = context.user_data.pop("new_alert_name", keywords)
        min_p = context.user_data.pop("new_alert_min", None)
        max_p = context.user_data.pop("new_alert_max", 0.0)

        effective_kw = build_effective_keywords(name, keywords)
        alert = await self.db.create_alert(
            user_id=user_id,
            name=name,
            keywords=effective_kw,
            min_price=min_p,
            max_price=max_p,
        )
        backfilled = await self.processor.backfill_alert(alert)
        extra = (
            f"\n📋 Já encontrei <b>{backfilled}</b> oferta(s) compatível(is) nas últimas 48h! Use /oqueperdi."
            if backfilled
            else ""
        )
        msg = (
            f"✅ <b>Alerta criado com sucesso!</b>\n\n"
            f"📦 Produto: <b>{html.escape(alert['name'])}</b>\n"
            f"💰 Alvo: <b>{format_price_target(alert)}</b>\n"
            f"🔑 Palavras-chave: <code>{html.escape(alert['keywords'])}</code>"
            f"{extra}"
        )
        if update.callback_query and update.callback_query.message:
            await update.callback_query.edit_message_text(msg, parse_mode=ParseMode.HTML)
        elif update.effective_message:
            await update.effective_message.reply_text(msg, parse_mode=ParseMode.HTML)
        return ConversationHandler.END

    async def cmd_cancel(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        context.user_data.pop("new_alert_name", None)
        context.user_data.pop("new_alert_min", None)
        context.user_data.pop("new_alert_max", None)
        context.user_data.pop("edit_alert_id", None)
        if update.effective_message:
            await update.effective_message.reply_text("Operação cancelada.")
        return ConversationHandler.END

    async def cmd_list_alerts(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user_id = await self._ensure_user(update)
        if user_id is None:
            return
        await self._send_alerts_list(update, user_id)

    async def _send_alerts_list(self, update: Update, user_id: int) -> None:
        alerts = await self.db.list_alerts(user_id)
        target_msg = update.effective_message
        if not target_msg:
            return

        if not alerts:
            await target_msg.reply_text(
                "Você ainda não tem nenhum alerta cadastrado.\n"
                "Use <code>/criaalerta</code> para criar o primeiro!",
                parse_mode=ParseMode.HTML,
            )
            return

        await target_msg.reply_text(
            f"🔔 <b>Seus alertas ativos ({len(alerts)}):</b>",
            parse_mode=ParseMode.HTML,
        )

        for alert in alerts:
            best = alert.get("best_week_offer")
            lines = [
                f"<b>{html.escape(alert['name'])}</b>",
                f"🎯 Alvo: <b>{format_price_target(alert)}</b>",
                f"🔑 Palavra-chave: <code>{html.escape(alert['keywords'])}</code>",
                f"• {alert['match_count']} aviso(s)",
            ]
            buttons: list[list[InlineKeyboardButton]] = []
            if best:
                dt_str = format_short_date(best.get("notified_at") or best.get("created_at"))
                lines.append(
                    f"🏆 Melhor da semana: <b>{format_brl(best['price'])}</b> "
                    f"na {html.escape(best.get('store', 'Loja'))} ({dt_str})"
                )
                if (best.get("url") or "").startswith("http"):
                    buttons.append([InlineKeyboardButton("🛒 Ver melhor oferta", url=best["url"])])

            buttons.append(
                [
                    InlineKeyboardButton("✏️ Mudar preço", callback_data=f"alert:edit:{alert['id']}"),
                    InlineKeyboardButton(
                        f"📋 {alert['offers_count']} ofertas",
                        callback_data=f"alert:offers:{alert['id']}",
                    ),
                    InlineKeyboardButton("🗑️", callback_data=f"alert:del:{alert['id']}"),
                ]
            )
            await target_msg.reply_text(
                "\n".join(lines),
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup(buttons),
            )

    async def cmd_remove_alert(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user_id = await self._ensure_user(update)
        if user_id is None or not update.effective_message:
            return
        alerts = await self.db.list_alerts(user_id)
        if not alerts:
            await update.effective_message.reply_text("Você não tem alertas para remover.")
            return

        buttons = [
            [
                InlineKeyboardButton(
                    f"🗑️ {a['name']} ({format_price_target(a)})",
                    callback_data=f"alert:del:{a['id']}",
                )
            ]
            for a in alerts
        ]
        await update.effective_message.reply_text(
            "Escolha qual alerta deseja remover:",
            reply_markup=InlineKeyboardMarkup(buttons),
        )

    async def cmd_what_i_missed(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user_id = await self._ensure_user(update)
        if user_id is None or not update.effective_message:
            return

        missed = await self.db.get_user_missed_offers(user_id, hours=48, limit=12)
        if not missed:
            await update.effective_message.reply_text(
                "Nenhuma oferta bateu com seus alertas nas últimas 48h.\n"
                "Dica: use /achadinhos para ver as promoções gerais ou /buscar para atualizar agora."
            )
            return

        lines = ["🕒 <b>Ofertas dos seus alertas (últimas 48h)</b>\n"]
        for idx, item in enumerate(missed[:8], start=1):
            raw_title = item["title"]
            if len(raw_title) > 90:
                raw_title = raw_title[:87].rstrip() + "..."
            title = html.escape(raw_title)
            store = html.escape(item.get("store", "Loja"))
            price = format_brl(item.get("price"))
            alert_name = html.escape(item.get("alert_name", ""))
            url = item.get("url", "")
            link_part = f' · <a href="{html.escape(url)}">Ver produto</a>' if url.startswith("http") else ""
            lines.append(
                f"{idx}. <b>{title}</b>\n"
                f"   💰 <b>{price}</b> · {store}{link_part}\n"
                f"   <i>Alerta: {alert_name}</i>\n"
            )

        await update.effective_message.reply_text(
            "\n".join(lines).strip(),
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )

    async def cmd_interests(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user_id = await self._ensure_user(update)
        if user_id is None:
            return
        await self._send_interests_menu(update, user_id, edit_existing=False)

    async def _send_interests_menu(
        self,
        update: Update,
        user_id: int,
        edit_existing: bool = False,
    ) -> None:
        selected = set(await self.db.get_user_interests(user_id))
        if selected:
            chosen_labels = ", ".join(get_category_meta(s).display for s in sorted(selected))
            status_line = f"<b>Selecionados:</b> {html.escape(chosen_labels)}"
        else:
            status_line = "<b>Selecionados:</b> 🌐 Todas as categorias (sem pré-filtro)"

        text = (
            "🎯 <b>Seus interesses nos Achadinhos</b>\n\n"
            "Toque nas categorias abaixo para gravar o que você quer ver primeiro em /achadinhos e no Mini App:\n\n"
            f"{status_line}"
        )

        rows: list[list[InlineKeyboardButton]] = []
        row: list[InlineKeyboardButton] = []
        for cat in CATEGORIES:
            mark = "✅" if cat.slug in selected else "⬜"
            row.append(
                InlineKeyboardButton(
                    f"{mark} {cat.emoji} {cat.label}",
                    callback_data=f"interest:toggle:{cat.slug}",
                )
            )
            if len(row) == 2:
                rows.append(row)
                row = []
        if row:
            rows.append(row)

        footer_row = [InlineKeyboardButton("🔥 Ver Achadinhos", callback_data="deals:mode:interests:0")]
        if selected:
            footer_row.insert(0, InlineKeyboardButton("🌐 Limpar (Ver tudo)", callback_data="interest:clear"))
        rows.append(footer_row)

        markup = InlineKeyboardMarkup(rows)
        if edit_existing and update.callback_query:
            await update.callback_query.edit_message_text(
                text,
                parse_mode=ParseMode.HTML,
                reply_markup=markup,
            )
        elif update.effective_message:
            await update.effective_message.reply_text(
                text,
                parse_mode=ParseMode.HTML,
                reply_markup=markup,
            )

    async def cmd_deals(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user_id = await self._ensure_user(update)
        if user_id is None or not update.effective_message:
            return
        await self._send_recent_deals(update, user_id=user_id, page=0, edit_existing=False, show_all=False)

    async def _send_recent_deals(
        self,
        update: Update,
        user_id: int,
        page: int = 0,
        edit_existing: bool = False,
        show_all: bool = False,
    ) -> None:
        user_interests = await self.db.get_user_interests(user_id)
        active_cats = None if (show_all or not user_interests) else user_interests
        all_offers = await self.db.get_recent_offers(hours=48, limit=60, categories=active_cats)

        if not all_offers:
            if active_cats:
                msg = (
                    "Nenhuma oferta recente encontrada nos seus interesses selecionados nas últimas 48h.\n"
                    "Você pode ver todas as ofertas ou ajustar seus interesses:"
                )
                kb = InlineKeyboardMarkup(
                    [
                        [
                            InlineKeyboardButton("🌐 Ver todas", callback_data="deals:mode:all:0"),
                            InlineKeyboardButton("🎯 Interesses", callback_data="menu:interests"),
                        ]
                    ]
                )
                if edit_existing and update.callback_query:
                    await update.callback_query.edit_message_text(msg, reply_markup=kb)
                elif update.effective_message:
                    await update.effective_message.reply_text(msg, reply_markup=kb)
                return

            msg = "Ainda não há ofertas capturadas nas últimas 48h. Use /buscar para atualizar agora!"
            if edit_existing and update.callback_query:
                await update.callback_query.edit_message_text(msg)
            elif update.effective_message:
                await update.effective_message.reply_text(msg)
            return

        per_page = 6
        total_pages = max(1, (len(all_offers) + per_page - 1) // per_page)
        page = max(0, min(page, total_pages - 1))
        start = page * per_page
        chunk = all_offers[start : start + per_page]

        mode_key = "all" if show_all else "interests"
        if active_cats:
            cats_label = " · ".join(get_category_meta(s).display for s in active_cats)
            header = f"🔥 <b>Achadinhos para você</b>  <i>({page + 1}/{total_pages})</i>\n🎯 <i>{html.escape(cats_label)}</i>\n"
        else:
            header = f"🔥 <b>Achadinhos recentes</b>  <i>({page + 1}/{total_pages})</i>\n"

        lines = [header]
        for offset, offer in enumerate(chunk, start=1):
            raw_title = offer["title"]
            if len(raw_title) > 90:
                raw_title = raw_title[:87].rstrip() + "..."
            title = html.escape(raw_title)
            price = format_brl(offer.get("price"))
            store = html.escape(offer.get("store", "Loja"))
            url = (offer.get("url") or "").strip()
            link = f' · <a href="{html.escape(url)}">Ver produto</a>' if url.startswith("http") else ""
            lines.append(
                f"{start + offset}. <b>{title}</b>\n"
                f"   💰 <b>{price}</b> · {store}{link}\n"
            )

        nav_row: list[InlineKeyboardButton] = []
        if page > 0:
            nav_row.append(
                InlineKeyboardButton("⬅️ Anterior", callback_data=f"deals:mode:{mode_key}:{page - 1}")
            )
        nav_row.append(InlineKeyboardButton("🔄 Atualizar", callback_data=f"deals:refresh:{mode_key}"))
        if page < total_pages - 1:
            nav_row.append(
                InlineKeyboardButton("Próxima ➡️", callback_data=f"deals:mode:{mode_key}:{page + 1}")
            )

        filter_row = [InlineKeyboardButton("🎯 Interesses", callback_data="menu:interests")]
        if user_interests:
            if show_all:
                filter_row.append(
                    InlineKeyboardButton("⭐ Só meus interesses", callback_data="deals:mode:interests:0")
                )
            else:
                filter_row.append(
                    InlineKeyboardButton("🌐 Ver tudo", callback_data="deals:mode:all:0")
                )

        kb_rows = [nav_row, filter_row]
        if self.settings.has_https_webapp:
            kb_rows.append(
                [
                    InlineKeyboardButton(
                        "📱 Abrir painel completo",
                        web_app=WebAppInfo(url=self.settings.webapp_url),
                    )
                ]
            )

        text = "\n".join(lines).strip()
        markup = InlineKeyboardMarkup(kb_rows)
        if edit_existing and update.callback_query:
            await update.callback_query.edit_message_text(
                text,
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
                reply_markup=markup,
            )
        elif update.effective_message:
            await update.effective_message.reply_text(
                text,
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
                reply_markup=markup,
            )

    async def cmd_force_scrape(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user_id = await self._ensure_user(update)
        if user_id is None or not update.effective_message:
            return

        rem = self.scrape_coordinator.seconds_remaining()
        if rem > 0:
            await update.effective_message.reply_text(
                f"⏳ As ofertas foram atualizadas há poucos segundos! Tente novamente em {rem}s ou veja /achadinhos."
            )
            return

        status_msg = await update.effective_message.reply_text(
            "🔍 Garimpando ofertas nos sites e canais do Telegram..."
        )
        summary = await self.scrape_coordinator.run_manual(
            web_scraper=self.web_scraper,
            tg_public=self.tg_public,
            enable_web=self.settings.enable_web_scrapers,
            enable_tg_public=self.settings.enable_telegram_public_channels,
        )
        if summary.get("throttled"):
            await status_msg.edit_text(
                f"⏳ Atualização recente em andamento! Tente novamente em {summary['retry_after']}s."
            )
            return

        await status_msg.edit_text(
            f"✅ Busca finalizada!\n"
            f"• Ofertas lidas: <b>{summary['total']}</b>\n"
            f"• Novas ofertas: <b>{summary['new_offers']}</b>\n"
            f"• Alertas disparados: <b>{summary['matches']}</b>",
            parse_mode=ParseMode.HTML,
        )

    async def cmd_sources(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user_id = await self._ensure_user(update)
        if user_id is None or not update.effective_message:
            return

        lines = ["📡 <b>Status das fontes de ofertas:</b>\n"]
        if self.settings.enable_web_scrapers:
            lines.append(f"<b>Sites:</b> {', '.join(self.settings.web_sources)}")
            if self.web_scraper and self.web_scraper.statuses:
                for st in self.web_scraper.statuses.values():
                    if st.last_error:
                        lines.append(f"  ⚠️ {st.name}: temporariamente indisponível")
                    else:
                        lines.append(f"  ✅ {st.name}: {st.last_count} oferta(s)")
            else:
                lines.append("  ⏳ Aguardando primeira coleta...")

        if self.settings.enable_telegram_public_channels and self.tg_public:
            ch_count = len(self.tg_public.channels)
            ok_count = sum(1 for s in self.tg_public.statuses.values() if not s.last_error)
            tot_items = sum(s.last_count for s in self.tg_public.statuses.values())
            lines.append("")
            lines.append(f"📣 <b>Canais do Telegram:</b> ✅ {ch_count} monitorados")
            if self.tg_public.statuses:
                lines.append(f"  • {ok_count}/{ch_count} online · {tot_items} ofertas na última leitura")

        if self.settings.enable_telegram_listener and self.tg_listener and self.tg_listener.is_running:
            lines.append("")
            lines.append(
                f"💬 <b>Grupos em tempo real:</b> ✅ {len(self.tg_listener.connected_channels)} ativo(s)"
            )

        stats = await self.db.get_stats(user_id=user_id)
        lines.append(
            f"\n📊 Total no banco: <b>{stats['total_offers']}</b> ofertas | <b>{stats['total_alerts']}</b> alerta(s) seu(s)"
        )
        await update.effective_message.reply_text("\n".join(lines), parse_mode=ParseMode.HTML)

    # ------------------------------------------------------------------
    # Callbacks de botões inline
    # ------------------------------------------------------------------
    async def cb_start_edit_price(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        query = update.callback_query
        if not query or not query.data:
            return ConversationHandler.END
        await query.answer()
        user_id = await self._ensure_user(update)
        if user_id is None:
            return ConversationHandler.END

        alert_id = int(query.data.split(":")[-1])
        alert = await self.db.get_alert(alert_id, user_id=user_id)
        if not alert:
            await query.message.reply_text("Alerta não encontrado.")
            return ConversationHandler.END

        context.user_data["edit_alert_id"] = alert_id
        await query.message.reply_text(
            f"✏️ Digite o novo preço máximo ou faixa para <b>{html.escape(alert['name'])}</b>:\n"
            f"<i>Atual: {format_price_target(alert)}</i>\n"
            f"Exemplos: <code>180</code> ou <code>50-180</code> (ou /cancelar)",
            parse_mode=ParseMode.HTML,
        )
        return ASK_NEW_PRICE

    async def conv_receive_new_price(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        user_id = await self._ensure_user(update)
        if user_id is None or not update.effective_message or not update.effective_message.text:
            return ConversationHandler.END

        alert_id = context.user_data.get("edit_alert_id")
        if not alert_id:
            return ConversationHandler.END

        min_p, max_p = parse_price_range(update.effective_message.text)
        if max_p is None:
            await update.effective_message.reply_text(
                "Preço inválido. Envie um valor como <code>180</code> ou <code>50-180</code>.",
                parse_mode=ParseMode.HTML,
            )
            return ASK_NEW_PRICE

        updated = await self.db.update_alert(
            alert_id=alert_id,
            user_id=user_id,
            min_price=min_p,
            max_price=max_p,
            clear_min_price=(min_p is None),
        )
        context.user_data.pop("edit_alert_id", None)
        if updated:
            await update.effective_message.reply_text(
                f"✅ Preço de <b>{html.escape(updated['name'])}</b> atualizado para <b>{format_price_target(updated)}</b>!",
                parse_mode=ParseMode.HTML,
            )
        return ConversationHandler.END

    async def cb_router(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        if not query or not query.data:
            return
        await query.answer()

        user_id = await self._ensure_user(update)
        if user_id is None:
            return

        data = query.data
        if data == "menu:list":
            await self._send_alerts_list(update, user_id)
        elif data == "menu:deals":
            await self._send_recent_deals(update, user_id=user_id, page=0, edit_existing=False)
        elif data == "menu:interests":
            await self._send_interests_menu(update, user_id=user_id, edit_existing=False)
        elif data.startswith("interest:toggle:"):
            slug = data.split(":")[-1]
            await self.db.toggle_user_interest(user_id, slug)
            await self._send_interests_menu(update, user_id=user_id, edit_existing=True)
        elif data == "interest:clear":
            await self.db.set_user_interests(user_id, [])
            await self._send_interests_menu(update, user_id=user_id, edit_existing=True)
        elif data.startswith("deals:mode:"):
            parts = data.split(":")
            mode_key = parts[2]
            page = int(parts[3])
            await self._send_recent_deals(
                update,
                user_id=user_id,
                page=page,
                edit_existing=True,
                show_all=(mode_key == "all"),
            )
        elif data.startswith("deals:refresh:"):
            mode_key = data.split(":")[-1]
            await self.scrape_coordinator.run_manual(
                web_scraper=self.web_scraper,
                tg_public=self.tg_public,
                enable_web=self.settings.enable_web_scrapers,
                enable_tg_public=self.settings.enable_telegram_public_channels,
            )
            await self._send_recent_deals(
                update,
                user_id=user_id,
                page=0,
                edit_existing=True,
                show_all=(mode_key == "all"),
            )
        elif data == "menu:help":
            await self.cmd_help(update, context)
        elif data == "menu:scrape":
            await self.cmd_force_scrape(update, context)
        elif data.startswith("alert:del:"):
            alert_id = int(data.split(":")[-1])
            deleted = await self.db.delete_alert(alert_id, user_id=user_id)
            if deleted:
                await query.edit_message_text("🗑️ Alerta removido com sucesso.")
            else:
                await query.edit_message_text("Alerta já removido ou não encontrado.")
        elif data.startswith("alert:offers:"):
            alert_id = int(data.split(":")[-1])
            alert = await self.db.get_alert(alert_id, user_id=user_id)
            if not alert:
                await query.message.reply_text("Alerta não encontrado.")
                return
            offers = await self.db.get_alert_offers(alert_id, user_id=user_id, limit=10)
            if not offers:
                await query.message.reply_text(
                    f"Ainda não houve ofertas registradas para <b>{html.escape(alert['name'])}</b>.",
                    parse_mode=ParseMode.HTML,
                )
                return
            lines = [f"📋 <b>Últimas ofertas para {html.escape(alert['name'])}:</b>\n"]
            for o in offers:
                dt_str = format_short_date(o.get("notified_at") or o.get("created_at"))
                url = o.get("url", "")
                link = f' <a href="{html.escape(url)}">[Ver]</a>' if url.startswith("http") else ""
                lines.append(
                    f"• <b>{format_brl(o.get('price'))}</b> — {html.escape(o['title'])} "
                    f"({html.escape(o.get('store', 'Loja'))}, {dt_str}){link}"
                )
            await query.message.reply_text(
                "\n".join(lines),
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
            )
