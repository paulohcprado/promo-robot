"""
Script interativo (execute 1 única vez) para autenticar sua conta no Telethon
e permitir que o PromoRobot ouça canais/grupos de ofertas em tempo real.

Uso no Windows:
    .venv\\Scripts\\python.exe scripts\\login_telegram.py
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from telethon import TelegramClient

from app.config import BASE_DIR, load_settings


async def main() -> None:
    settings = load_settings()
    if not settings.telegram_api_id or not settings.telegram_api_hash:
        print("ERRO: Preencha TELEGRAM_API_ID e TELEGRAM_API_HASH no arquivo .env primeiro.")
        print("Obtenha gratuitamente em: https://my.telegram.org -> API development tools")
        sys.exit(1)

    session_file = BASE_DIR / "data" / "telegram_listener"
    session_file.parent.mkdir(parents=True, exist_ok=True)

    print("Conectando ao Telegram para criar a sessão local...")
    client = TelegramClient(str(session_file), settings.telegram_api_id, settings.telegram_api_hash)
    await client.start(phone=settings.telegram_phone or None)
    me = await client.get_me()
    print(f"Login realizado com sucesso! Conta conectada: {me.first_name} (@{me.username or 'sem_user'})")
    print(f"Sessão salva em: {session_file}.session")

    print("\nAlguns dos seus grupos/canais disponíveis:")
    count = 0
    async for dialog in client.iter_dialogs(limit=40):
        if dialog.is_channel or dialog.is_group:
            username = getattr(dialog.entity, "username", None)
            ref = f"@{username}" if username else str(dialog.id)
            print(f"  - {dialog.name}: {ref}")
            count += 1
    if count == 0:
        print("  (Nenhum grupo ou canal encontrado nos últimos 40 chats)")

    await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
