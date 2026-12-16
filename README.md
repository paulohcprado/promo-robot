# 🤖 PromoRobot — Monitor Gratuito e Open-Source de Promoções no Telegram

[![Telegram Bot](https://img.shields.io/badge/Usar%20no%20Telegram-%40Robo__Promocao__Brasil__bot-26A5E4?logo=telegram&logoColor=white)](https://t.me/Robo_Promocao_Brasil_bot)
[![Python CI](https://github.com/paulohcprado/promo-robot/actions/workflows/python-ci.yml/badge.svg)](https://github.com/paulohcprado/promo-robot/actions/workflows/python-ci.yml)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://github.com/paulohcprado/promo-robot)
[![Privacy by Design](https://img.shields.io/badge/Culture-Privacy%20by%20Design-00C853)](./PRIVACY.md)
[![Security Policy](https://img.shields.io/badge/Security-SECURITY.md-1E88E5)](./SECURITY.md)
[![Release](https://img.shields.io/badge/Release-v1.0.1-2b9af3)](https://github.com/paulohcprado/promo-robot/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](./LICENSE)

[⚡ Usar Agora (Sem Instalar Nada)](#-usar-agora-sem-instalar-nada) | [📖 A História](#-a-história--por-que-o-promorobot-surgiu) | [✨ Funcionalidades](#-funcionalidades) | [🔒 Privacidade](./PRIVACY.md) | [🛡️ Segurança](./SECURITY.md) | [🛠️ Rodar Própria Instância](#%EF%B8%8F-para-desenvolvedores--rodar-sua-própria-instância-opcional) | [📝 Changelog](./CHANGELOG.md)

---

> **“Economizar tempo e dinheiro não deveria exigir silenciar 30 grupos de spam, aceitar limites artificiais de alertas ou passar por uma teia de redirecionamentos de afiliados.”**

**PromoRobot** é um monitor de ofertas **gratuito e de código aberto** para o Telegram que combina um **Bot interativo** com um **Telegram Mini App visual** (*Meus alertas* e *Achadinhos*). Você informa o produto que deseja comprar e a sua **faixa de preço** (mínimo opcional + máximo); o robô garimpa promoções em sites agregadores e canais públicos do Telegram, limpa os links para apontar **direto para o produto na loja** e envia o alerta no chat somente quando a oferta realmente interessa.

> **Versão atual: `v1.0.1`** — Pronto para usar direto no Telegram em 30 segundos (ou hospedar sua própria instância, se preferir).

---

## ⚡ Usar Agora (Sem Instalar Nada)

> **Você NÃO precisa instalar Python, criar conta de desenvolvedor nem configurar nada para usar o PromoRobot!**

Basta abrir o bot público no Telegram e começar em 3 cliques:

1. Acesse **👉 [@Robo_Promocao_Brasil_bot](https://t.me/Robo_Promocao_Brasil_bot)** no Telegram (celular, PC ou Web).
2. Toque em **Iniciar** (`/start`).
3. Toque no botão azul **📱 Abrir PromoRobot** para criar seus alertas, definir a faixa de preço e escolher seus **🎯 Interesses** (ou use `/criaalerta` e `/interesses` direto no chat).

Pronto! Assim que surgir uma promoção dentro do seu filtro, o bot te avisa na hora com o **link direto do produto na loja** — gratuito, sem spam e sem links de afiliado.

### 💡 Comandos Rápidos no Chat

- `/criaalerta` — fluxo guiado passo a passo para criar um alerta
- `/criaalerta Fralda Pampers XG | 210` — atalho rápido: avisa até R$ 210,00
- `/criaalerta Notebook i5 | 2000-3500` — faixa de preço: avisa entre R$ 2.000 e R$ 3.500
- `/criaalerta Fralda Pampers | 90 | xg -pants` — combina automaticamente e exclui `-pants`
- `/interesses` — grava categorias favoritas (🍼 Bebês, 🏠 Casa, 💻 Tecnologia, etc.) para pré-filtrar `/achadinhos` e o Mini App
- `/achadinhos` — últimas promoções limpas e paginadas
- `/oqueperdi` — melhores ofertas dos seus alertas nas últimas 48h
- `/listaalertas` e `/removealerta` — gerenciar seus alertas

---

## 📖 A História — Por que o PromoRobot surgiu

O **PromoRobot** nasceu de uma dor cotidiana muito familiar para quem compra online no Brasil:

1. **O dilema dos grupos de promoções:** você entra em vários grupos do Telegram para não perder descontos reais, mas em poucos dias recebe centenas de mensagens irrelevantes por hora — acaba silenciando tudo e perdendo justamente a oferta que queria.
2. **Limites artificiais e caixa-preta:** ao conhecer bots prontos de alerta de ofertas no Telegram, a experiência de criar filtros por produto + preço-alvo era ótima, mas vinha travada em limites pequenos (como apenas 5 alertas), dependente de servidores fechados e focada em redirecionamentos de links de afiliado.
3. **A decisão de construir aberto e limpo:** em vez de depender de uma caixa-preta ou replicar o modelo de spam de afiliados, construímos uma alternativa **100% transparente e de código aberto**:
   - **Sem injeção de links de afiliado** — pelo contrário, o [resolvedor de URLs](./app/url_resolver.py) desembrulha encurtadores e remove parâmetros de rastreamento (`utm_*`, `tag=`, `gclid`, etc.) para entregar o **link direto do produto na loja**.
   - **Sem precisar de conta secundária do Telegram** — em vez de arriscar banimento em contas novas entrando em 100 grupos, o PromoRobot lê **canais públicos oficiais via `https://t.me/s/<canal>`** somados a sites agregadores brasileiros (**Pelando**, **Promobit** e **RSS**), mantendo suporte opcional ao Telethon apenas para quem quiser ouvir grupos privados.
   - **Roda em qualquer lugar** — leve o suficiente (~100–150 MB de RAM) para rodar em um PC Windows, uma VPS de 1 GB ou até transformar um smartphone Android reserva em um mini servidor 24h via Termux.

---

## 🔒 Nossa Cultura: *Privacy by Design*

Seguindo os princípios de **Privacy by Design** (detalhados em [PRIVACY.md](./PRIVACY.md)):

- **Zero links de afiliado e zero rastreadores:** as URLs das lojas são limpas antes de chegar ao usuário (na Amazon, normalizadas para `https://www.amazon.com.br/dp/ASIN`).
- **Dados mínimos e locais:** o banco SQLite local guarda apenas o `telegram_id`, seus alertas, interesses e ofertas recentes — sem telemetria, sem analytics de terceiros e sem venda de dados.
- **Isolamento multiusuário estrito:** cada pessoa autenticada no Telegram vê, edita e exclui exclusivamente seus próprios alertas e interesses.
- **Autenticação criptográfica no Mini App:** todas as chamadas da API validam `X-Telegram-Init-Data` via **HMAC-SHA256** com expiração de **24 horas** (`auth_date`), bloqueando acessos externos via túnel/proxy fora do Telegram.
- **Respeito ao bloqueio:** se um usuário bloquear o bot no Telegram (`Forbidden`), seus alertas são pausados automaticamente sem spam de retentativas.

---

## ✨ Funcionalidades

### 🤖 Bot do Telegram
- **Comandos registrados automaticamente no menu `/`:**
  - `/start` — boas-vindas, menu interativo e atualização do botão azul do Mini App
  - `/criaalerta` — criação guiada passo a passo ou atalho rápido em 1 linha
  - `/listaalertas` — cards de cada alerta com preço-alvo, melhor oferta da semana e edição/remoção inline
  - `/removealerta` — exclusão em 1 toque
  - `/oqueperdi` — resumo das ofertas compatíveis dos seus alertas nas últimas 48h
  - `/achadinhos` — lista limpa e paginada (6 itens por página) já **pré-filtrada pelos seus interesses**
  - `/interesses` — seletor clicável para gravar temas favoritos (🍼 Bebês, 🏠 Casa, 💻 Tecnologia, 🎮 Games, 🛒 Mercado, 👟 Moda, 🐾 Pets, 🔧 Ferramentas)
  - `/buscar` — força uma coleta imediata (com cooldown anti-abuso em modo público)
  - `/fontes` — status resumido das fontes monitoradas
  - `/ajuda` — guia rápido de comandos e dicas de busca
- **Notificações em tempo real** com título limpo, preço em destaque, alvo configurado, loja e botão direto **🛒 Ver produto**.

### 📱 Telegram Mini App Visual
- **Aba `🔔 Meus alertas`:** crie alertas com **faixa de preço (mínimo opcional + máximo)**, edite valores, veja a **melhor oferta da semana**, abra o histórico de ofertas com **gráfico SVG de evolução de preço** e remova alertas.
- **Aba `🔥 Achadinhos`:** feed das últimas 48h com busca instantânea, **chips de categorias**, modal **🎯 Meus interesses** sincronizado com o chat e atalho **🔔 Criar alerta** direto a partir de qualquer oferta.
- **Tema adaptativo:** respeita automaticamente o modo claro/escuro do Telegram (`--tg-theme-*`).

### 🧠 Motor de Extração, Classificação e Matching Inteligente
- **Extrator de preços BR ([app/parser.py](./app/parser.py)):** ignora parcelamentos (`10x de R$ 29,90`), preços riscados (`De R$ 199,90`), frete e preços unitários (`R$ 1,19 / Tira`) para capturar sempre o preço promocional real.
- **Limpeza de títulos do Telegram:** remove cabeçalhos de canal (`#Hashtag@Canal`), setas e emojis excessivos para extrair o nome real do produto.
- **Filtro inteligente ([app/matcher.py](./app/matcher.py)):**
  - Combina automaticamente complementos ao nome do produto (ex.: produto `Fralda Pampers` + detalhe `xg` → `Fralda Pampers xg`).
  - Suporta **sinônimos (OU)** separados por vírgula (`pampers xg, pampers xxg`).
  - Suporta **exclusões** com hífen (`pampers xg -pants`).
  - Suporta **faixa de preço** (`min_price` até `max_price`) para evitar acessórios baratos.
- **Classificação automática ([app/categories.py](./app/categories.py)):** categoriza cada oferta em 8 nichos principais para alimentar o pré-filtro de interesses.
- **Links diretos das lojas ([app/url_resolver.py](./app/url_resolver.py)):** extrai `sourceUrl` do Pelando, resolve `/Redirect/to/` do Promobit e desembrulha encurtadores (`amzn.to`, `a.co`, `meli.la`, `shope.ee`, `awin1`, etc.) até a página final do produto.

### 📡 Fontes de Ofertas
1. **Sites agregadores + RSS ([app/collectors/web_scrapers.py](./app/collectors/web_scrapers.py)):** Pelando, Promobit e feeds RSS opcionais.
2. **Canais públicos do Telegram sem login ([app/collectors/telegram_public.py](./app/collectors/telegram_public.py)):** coleta via `https://t.me/s/<canal>` com **18 canais brasileiros pré-configurados** (geral, Amazon, Mercado Livre, Shopee, Hardware/PC Gamer, Bebês e Pet), sem precisar de conta secundária nem `api_id`.
3. **Grupos privados em tempo real via Telethon ([app/collectors/telegram_listener.py](./app/collectors/telegram_listener.py)):** módulo opcional para quem quiser monitorar grupos fechados.

---

## 🏗️ Arquitetura

```text
  [ Pelando / Promobit / RSS ]   [ 18 Canais Públicos t.me/s ]   [ Telethon (opcional) ]
                \                              |                             /
                 v                             v                            v
           +----------------------------------------------------------------------+
           |   Parser BR + URL Resolver (Link Direto) + Classificador Categorias  |
           +----------------------------------------------------------------------+
                                               |
                                               v
           +----------------------------------------------------------------------+
           |     OfferProcessor (Deduplicação + Matching + Faixa de Preço)        |
           |                      + SQLite Local (WAL)                            |
           +-------------------+--------------------------------------------------+
                               |                                |
                               v                                v
                  +------------------------+        +------------------------+
                  |  Bot do Telegram       |        |  FastAPI + Mini App    |
                  |  (Comandos & Alertas)  |        |  (HMAC-SHA256 WebApp)  |
                  +------------------------+        +------------------------+
```

---

## 🗺️ Mapa Clicável do Código

| Caminho | Responsabilidade |
|---|---|
| [main.py](./main.py) | Ponto de entrada assíncrono: inicializa SQLite, Bot, coletores, coordenador anti-spam e servidor FastAPI |
| [app/config.py](./app/config.py) | Carregamento tipado de variáveis do `.env`, limites de modo público e lista padrão de canais |
| [app/database.py](./app/database.py) | Persistência em SQLite nativo (`sqlite3` + WAL + `asyncio.Lock`), alertas, ofertas, matches e interesses |
| [app/parser.py](./app/parser.py) | Extração de preço promocional BR (ignorando parcelas/tira/frete), títulos limpos, detecção de loja e fingerprint |
| [app/url_resolver.py](./app/url_resolver.py) | Resolução de redirecionamentos/encurtadores e limpeza de parâmetros de afiliado/rastreamento |
| [app/categories.py](./app/categories.py) | Classificação automática de ofertas em 8 categorias de interesse |
| [app/matcher.py](./app/matcher.py) | Motor de correspondência (sinônimos, exclusões, faixa de preço), deduplicação e `ScrapeCoordinator` |
| [app/bot.py](./app/bot.py) | Bot `python-telegram-bot` com comandos, conversas guiadas, paginação, interesses e auto-pausa em `Forbidden` |
| [app/webapp.py](./app/webapp.py) | API REST FastAPI, validação HMAC-SHA256 + `auth_date`, isolamento multiusuário e proteção de preview local |
| [app/collectors/web_scrapers.py](./app/collectors/web_scrapers.py) | Coletores do Pelando (Astro JSON `sourceUrl`), Promobit (`__NEXT_DATA__` + redirect), Gatry e RSS |
| [app/collectors/telegram_public.py](./app/collectors/telegram_public.py) | Coletor de canais públicos via `https://t.me/s/<canal>` sem login/conta extra |
| [app/collectors/telegram_listener.py](./app/collectors/telegram_listener.py) | Ouvinte opcional em tempo real via Telethon para grupos privados |
| [web/index.html](./web/index.html) / [web/app.js](./web/app.js) / [web/styles.css](./web/styles.css) | Interface do Telegram Mini App (*Meus alertas*, *Achadinhos*, chips de interesse e gráfico de preços) |
| [scripts/start_with_tunnel.py](./scripts/start_with_tunnel.py) | Inicializador com Cloudflare Quick Tunnel (HTTP/2) e atualização automática de `WEBAPP_URL` |
| [scripts/setup_termux.sh](./scripts/setup_termux.sh) / [scripts/start_android.sh](./scripts/start_android.sh) | Instalação e execução 24h em smartphones Android via Termux |
| [tests/test_core.py](./tests/test_core.py) | Suite `pytest` (12 testes): parser, URL cleaner, categorias, matcher, SQLite, HMAC e isolamento público |

---

## 🛠️ Para Desenvolvedores — Rodar Sua Própria Instância (Opcional)

> Esta seção é **opcional** — serve apenas se você quiser hospedar uma cópia própria do bot no seu computador, VPS ou celular Android. Para apenas usar o serviço pronto, clique em [@Robo_Promocao_Brasil_bot](https://t.me/Robo_Promocao_Brasil_bot).

### 1. Crie seu Bot no Telegram
1. Converse com **@BotFather** no Telegram e envie `/newbot`.
2. Escolha nome e username (terminando com `bot`) e copie o **Token**.
3. *(Opcional para bots públicos)* Configure `/setdescription`, `/setabouttext` e `/setuserpic`.

### 2. Configure o `.env`
Copie [.env.example](./.env.example) para `.env` e preencha `BOT_TOKEN=`.
- Para **bot público**, mantenha `ALLOWED_USER_IDS=` vazio e `ALLOW_LOCAL_PREVIEW=false`.
- Para **uso privado**, coloque seu ID numérico do Telegram em `ALLOWED_USER_IDS=`.

### 3. Execute na sua plataforma preferida

#### 💻 Windows
- **Apenas Bot + Mini App local:** duplo clique em [run.bat](./run.bat) (ou `.venv\Scripts\python.exe main.py`).
- **Bot + Mini App dentro do Telegram (com túnel HTTPS gratuito):** duplo clique em [run_with_miniapp.bat](./run_with_miniapp.bat).

#### 🐧 Linux / VPS 24h (Ubuntu + Caddy)
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
# Edite .env com BOT_TOKEN e WEBAPP_URL=https://promo.seudominio.com
.venv/bin/python main.py
```
Aponte um proxy reverso **Caddy** (`reverse_proxy 127.0.0.1:8000`) para HTTPS automático com Let's Encrypt e gerencie com `systemd`.

#### 📱 Android 24h (Celular reserva via Termux, sem root)
1. Instale o **Termux** oficial (GitHub/F-Droid).
2. Copie o projeto para o aparelho e execute [scripts/setup_termux.sh](./scripts/setup_termux.sh).
3. Inicie com [scripts/start_android.sh](./scripts/start_android.sh) *(dica: ative limite de carga em 80% no aparelho)*.

---

## 🧪 Testes Automatizados

```bash
.venv/bin/python -m pytest -v tests
```
*(No Windows: `.venv\Scripts\python.exe -m pytest -v tests`)*

---

## 📄 Licença

Distribuído sob a licença **MIT**. Veja [LICENSE](./LICENSE) para mais detalhes.
