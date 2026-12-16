# Changelog

Todas as mudanças notáveis do **PromoRobot** são documentadas neste arquivo.

O formato é baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/),
e este projeto segue [Versionamento Semântico](https://semver.org/lang/pt-BR/).

## [1.0.1] — 2026-12-15

### Alterado
- **README.md:** adicionada seção em destaque **⚡ Usar Agora (Sem Instalar Nada)** no topo com link direto para o bot público [@Robo_Promocao_Brasil_bot](https://t.me/Robo_Promocao_Brasil_bot) e comandos rápidos; instruções de deploy (*self-hosted*) movidas para seção claramente marcada como opcional para desenvolvedores.

## [1.0.0] — 2026-12-15

Primeiro lançamento público estável do **PromoRobot**.

### Adicionado
- **Bot do Telegram completo (`app/bot.py`):**
  - Comandos registrados automaticamente: `/start`, `/criaalerta`, `/listaalertas`, `/removealerta`, `/oqueperdi`, `/achadinhos`, `/interesses`, `/buscar`, `/fontes`, `/ajuda`.
  - Criação guiada passo a passo e atalho em 1 linha com suporte a **faixa de preço** (`min-max`), sinônimos (`,`) e termos negativos (`-termo`).
  - Lista paginada e limpa de `/achadinhos` (6 itens por página) já pré-filtrada pelos interesses gravados do usuário.
  - Auto-pausa de alertas quando um usuário bloqueia o bot (`Forbidden`) e reativação automática no `/start`.
- **Telegram Mini App visual (`app/webapp.py`, `web/`):**
  - Abas **🔔 Meus alertas** e **🔥 Achadinhos** com tema adaptativo claro/escuro do Telegram.
  - Histórico de ofertas por alerta com **gráfico SVG de evolução de preço** e destaque da **melhor oferta da semana**.
  - Chips rápidos de categorias e modal **🎯 Meus interesses** sincronizados com o chat.
  - Tela amigável orientando abrir pelo Telegram quando acessado diretamente fora do app.
- **Links diretos sem afiliado (`app/url_resolver.py`):**
  - Extração de `sourceUrl` direto do Pelando, resolução de `/Redirect/to/` do Promobit e desempacotamento de encurtadores/afiliados (`amzn.to`, `a.co`, `meli.la`, `shope.ee`, `awin1`, etc.).
  - Remoção automática de parâmetros de rastreamento (`utm_*`, `tag=`, `gclid`, `pd_rd_*`, etc.) e normalização canônica da Amazon (`/dp/ASIN`).
- **Coleta multi-fonte (`app/collectors/`):**
  - Sites agregadores (**Pelando**, **Promobit**) e feeds **RSS** customizáveis.
  - Coletor de **canais públicos do Telegram via `https://t.me/s/<canal>`** sem necessidade de conta secundária ou `api_id`, com 18 canais brasileiros pré-configurados.
  - Suporte opcional a grupos privados em tempo real via **Telethon**.
- **Classificação automática por interesses (`app/categories.py`):**
  - 8 categorias principais (Bebês, Casa, Tecnologia, Games, Mercado, Moda e Esporte, Pets e Ferramentas) com migração automática em bancos existentes.
- **Segurança para modo público:**
  - Validação HMAC-SHA256 + expiração de 24h (`auth_date`) no `initData` do Telegram.
  - Proteção do modo preview local contra requisições externas via túnel/proxy (`X-Forwarded-For` / `CF-Connecting-IP`).
  - Isolamento estrito multiusuário, limite configurável `MAX_ALERTS_PER_USER` e `ScrapeCoordinator` com cooldown anti-spam.
- **Suporte multiplataforma e automação:**
  - Scripts para **Windows** (`run.bat`, `run_with_miniapp.bat`), **Android/Termux 24h** (`setup_termux.sh`, `start_android.sh`) e **CI no GitHub Actions** (`python-ci.yml`).
  - 12 testes automatizados (`pytest`) cobrindo parser, URL cleaner, categorias, matching, SQLite, HMAC e segurança multiusuário.
