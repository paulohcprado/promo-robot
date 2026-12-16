# 🔒 Privacy by Design — PromoRobot

O **PromoRobot** foi construído com transparência e respeito aos dados de quem usa. Este documento explica exatamente quais dados são tratados, por que existem e como são protegidos.

## 1. Quais dados são armazenados (e onde)
Todo o armazenamento é feito localmente em um banco **SQLite** na instância onde o bot roda (`data/promo_robot.db`):

| Dado | Finalidade |
|---|---|
| `telegram_id`, `username` e `first_name` | Identificar sua conta no Telegram para entregar seus alertas e isolar seus dados no Mini App |
| Seus alertas (`name`, `keywords`, `min_price`, `max_price`) | Comparar novas ofertas com o que você pediu para monitorar |
| Seus interesses (`category`) | Pré-filtrar a lista de `/achadinhos` e o Mini App |
| Ofertas coletadas e histórico de matches | Evitar alertas duplicados, exibir `/oqueperdi` e calcular a melhor oferta da semana |

## 2. O que o PromoRobot NÃO faz
- **Não vende nem compartilha dados** com terceiros, anunciantes ou corretores de dados.
- **Não injeta links de afiliado** nas ofertas — pelo contrário, o [app/url_resolver.py](./app/url_resolver.py) remove parâmetros de rastreamento e afiliação (`utm_*`, `tag=`, `gclid`, `fbclid`, `pd_rd_*`, etc.) para entregar o link direto da loja.
- **Não possui telemetria nem trackers** no Mini App (zero Google Analytics, Meta Pixel ou scripts de rastreamento; apenas o SDK oficial `telegram-web-app.js`).
- **Não exige sua conta pessoal do Telegram** para monitorar canais públicos (usa a prévia web pública `https://t.me/s/<canal>`).

## 3. Isolamento e Segurança no Mini App
- Todas as requisições autenticadas exigem o cabeçalho `X-Telegram-Init-Data`, validado no servidor com **HMAC-SHA256** derivado do `BOT_TOKEN` e janela de validade de **24 horas** (`auth_date`).
- Todas as operações de leitura, edição e exclusão de alertas e interesses filtram estritamente pelo `user_id` autenticado.
- Mesmo quando `ALLOW_LOCAL_PREVIEW=true` é usado durante desenvolvimento, o servidor bloqueia automaticamente qualquer tentativa de acesso sem assinatura que venha de fora de `127.0.0.1` ou através de proxies/túneis (`X-Forwarded-For`, `CF-Connecting-IP`, `X-Real-IP`).

## 4. Controle do Usuário
- Você pode apagar qualquer alerta imediatamente via `/removealerta` ou no botão 🗑️ do Mini App.
- Você pode limpar seus interesses a qualquer momento em `/interesses` ou no Mini App.
- Se você bloquear o bot no Telegram, o sistema detecta automaticamente (`Forbidden`) e pausa o envio de alertas para a sua conta.
