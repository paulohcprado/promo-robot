# 🛡️ Política de Segurança — PromoRobot

## Versões suportadas
| Versão | Suporte de segurança |
|---|---|
| `1.0.x` | ✅ Ativo |

## Boas práticas obrigatórias ao hospedar uma instância pública
1. **Nunca versione o `.env` nem a pasta `data/`:** ambos já estão no [.gitignore](./.gitignore).
2. **Proteja o `BOT_TOKEN`:** trate o token do `@BotFather` como uma senha. Se suspeitar de vazamento, gere um novo imediatamente com `/revoke` no `@BotFather`.
3. **Mantenha `ALLOW_LOCAL_PREVIEW=false` em produção:** garante que o Mini App aceite apenas sessões assinadas pelo Telegram (`X-Telegram-Init-Data`).
4. **Configure limites saudáveis:** mantenha `MAX_ALERTS_PER_USER` (ex.: `30`) e `MANUAL_SCRAPE_COOLDOWN_SECONDS` (ex.: `60`) para evitar abuso de recursos.
5. **Use HTTPS válido:** nunca exponha o Mini App em HTTP puro na internet (use Caddy/Let's Encrypt, Cloudflare Tunnel ou Tailscale Funnel).
6. **Se usar Telethon (opcional para grupos privados):** proteja o arquivo `data/telegram_listener.session` como uma credencial sensível e nunca faça commit dele.

## Como reportar uma vulnerabilidade
Se você encontrar uma falha de segurança (por exemplo, quebra de isolamento entre usuários, falha na validação de `initData`, XSS no Mini App ou vazamento de credenciais):
- **Não abra uma issue pública** com os detalhes de exploração.
- Utilize o recurso **Private Vulnerability Reporting** na aba *Security* do repositório no GitHub (ou entre em contato com o mantenedor de forma privada).
- Responderemos o mais rápido possível com confirmação e correção em release dedicada.
