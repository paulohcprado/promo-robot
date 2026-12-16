#!/data/data/com.termux/files/usr/bin/bash
set -e

cd "$HOME/promo_robot"

# Mantém CPU/rede acordados com a tela desligada
termux-wake-lock || true

echo "=== [PromoRobot] Iniciando no OnePlus (Android) ==="

# Se CLOUDFLARED_TUNNEL_TOKEN estiver configurado no .env, usa túnel FIXO com seu domínio!
# Caso contrário, abre um túnel rápido gratuito (trycloudflare.com) automaticamente.
if grep -q "^CLOUDFLARED_TUNNEL_TOKEN=.\+" .env 2>/dev/null; then
    TOKEN=$(grep "^CLOUDFLARED_TUNNEL_TOKEN=" .env | head -n 1 | cut -d '=' -f2-)
    echo "[PromoRobot] Iniciando Cloudflare Tunnel FIXO (com seu dominio)..."
    cloudflared tunnel --no-autoupdate --protocol http2 run --token "$TOKEN" >/tmp/cloudflared.log 2>&1 &
    CF_PID=$!
    trap "kill $CF_PID 2>/dev/null || true" EXIT
    sleep 3
    .venv/bin/python main.py
else
    echo "[PromoRobot] Iniciando com Cloudflare Quick Tunnel automatico..."
    .venv/bin/python scripts/start_with_tunnel.py
fi
