# PromoRobot — Seu Monitor Pessoal de Ofertas no Telegram

Ferramenta pessoal de monitoramento de promoções diretamente no Telegram, com **Bot interativo** e **Mini App visual** (abas *Meus alertas* e *Achadinhos*, histórico de preços e melhor oferta da semana), sem limite de alertas e sem links de afiliado.

---

## O que ele faz

- **Alertas ilimitados** com nome do produto, **faixa de preço** (mínimo opcional + máximo) e palavras-chave com sinônimos (`,`) e exclusões (`-termo`).
- **Garimpo automático em duas frentes**:
  1. **Sites de promoções** (Gatry, Pelando, Promobit e feeds RSS extras) a cada 3 minutos.
  2. **Canais e grupos do Telegram em tempo real** (opcional, via Telethon), capturando ofertas assim que forem postadas.
- **Notificação instantânea no Telegram** com preço, loja, origem e botão direto `Ver oferta`.
- **Telegram Mini App** igual ao app de referência:
  - Aba **Meus alertas**: criar, alterar preço, ver melhor oferta da semana, histórico com gráfico de preço e excluir.
  - Aba **Achadinhos**: feed das ofertas das últimas 48h com filtro instantâneo e criação rápida de alerta.
- **Comandos no chat**: `/start`, `/criaalerta`, `/listaalertas`, `/removealerta`, `/oqueperdi`, `/achadinhos`, `/buscar`, `/fontes`, `/ajuda`.

---

## Passo a passo para rodar no Windows

### 1. Crie seu Bot no Telegram (2 minutos)
1. Abra o Telegram e procure por **@BotFather**.
2. Envie `/newbot`, escolha um nome (ex: `Meu PromoRobot`) e um username terminado em `bot` (ex: `meu_promorobot_bot`).
3. Copie o **Token** gerado pelo BotFather.

### 2. Configure o arquivo `.env`
1. Copie `.env.example` para `.env`.
2. Cole seu token em `BOT_TOKEN=...`.

### 3. Inicie o PromoRobot
Basta dar duplo clique em `run.bat` ou executar no PowerShell:

```powershell
.venv\Scripts\python.exe main.py
```

- O bot já fica online imediatamente no Telegram (envie `/start` para ele!).
- O painel visual também abre localmente no seu navegador em `http://127.0.0.1:8000`.

---

## Como abrir o Mini App visual DENTRO do Telegram (1 clique no Windows)

O projeto já inclui o `cloudflared` em `tools\cloudflared.exe` e o atalho `run_with_miniapp.bat`.

Basta dar duplo clique em **`run_with_miniapp.bat`** (ou executar `.venv\Scripts\python.exe scripts\start_with_tunnel.py`):
1. Ele abre automaticamente um túnel HTTPS gratuito da Cloudflare para `http://127.0.0.1:8000`.
2. Atualiza `WEBAPP_URL=` no `.env` sozinho.
3. Inicia o bot e configura o botão azul **Abrir PromoRobot** ao lado da caixa de mensagem no Telegram!

---

## Canais do Telegram (sem precisar de conta extra!)

Por padrão, o PromoRobot já vem configurado com **18 canais públicos brasileiros** ativos (ofertas gerais, Amazon, Mercado Livre, Shopee, Hardware/PC Gamer, Bebês/Fraldas e Pet) lidos diretamente via `https://t.me/s/<canal>` — **sem precisar criar conta secundária, sem `api_id` e sem risco de banimento**.

Para adicionar ou remover canais públicos, basta editar `TELEGRAM_PUBLIC_CHANNELS=` em `.env`.

### Opcional: grupos privados/fechados em tempo real (Telethon)

Use esta opção **somente** se quiser monitorar grupos fechados que não têm prévia pública `t.me/s/...`:

1. Acesse [https://my.telegram.org](https://my.telegram.org), faça login com seu número e vá em **API development tools** para pegar seu `api_id` e `api_hash`.
2. No arquivo `.env`, preencha:
   ```env
   ENABLE_TELEGRAM_LISTENER=true
   TELEGRAM_API_ID=12345678
   TELEGRAM_API_HASH=seu_api_hash_aqui
   TELEGRAM_PHONE=+5511999999999
   TELEGRAM_CHANNELS=@canal_ofertas_1, @canal_ofertas_2
   ```
3. Execute uma única vez o script de login (ele pedirá o código enviado no seu Telegram e listará seus grupos/canais):
   ```powershell
   .venv\Scripts\python.exe scripts\login_telegram.py
   ```
4. Reinicie o PromoRobot (`main.py`). Agora toda oferta postada nesses canais será analisada em tempo real!

---

## Exemplos de uso no chat

- `/criaalerta` — inicia conversa guiada passo a passo
- `/criaalerta Fralda Pampers XG | 210` — avisa até R$ 210,00
- `/criaalerta Notebook i5 | 2000-3500` — avisa entre R$ 2.000 e R$ 3.500
- `/criaalerta Pampers XG | 80 | pampers xg, pampers xxg -pants` — sinônimos e exclusão
