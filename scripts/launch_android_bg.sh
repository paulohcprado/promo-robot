#!/data/data/com.termux/files/usr/bin/bash
set -e

export HOME=/data/data/com.termux/files/home
export PREFIX=/data/data/com.termux/files/usr
export PATH="$PREFIX/bin:$PATH"
export TMPDIR="$PREFIX/tmp"

cd "$HOME/promo_robot"

# Encerra instâncias anteriores se houver
pkill -f "start_with_tunnel.py" 2>/dev/null || true
pkill -f "promo_robot/main.py" 2>/dev/null || true
pkill -f "cloudflared" 2>/dev/null || true
sleep 1

# Cria atalho simples ~/iniciar.sh para reiniciar facilmente se o celular reiniciar
cat << 'EOF' > "$HOME/iniciar.sh"
#!/data/data/com.termux/files/usr/bin/bash
export HOME=/data/data/com.termux/files/home
export PREFIX=/data/data/com.termux/files/usr
export PATH="$PREFIX/bin:$PATH"
export TMPDIR="$PREFIX/tmp"
cd "$HOME/promo_robot"
termux-wake-lock 2>/dev/null || true
pkill -f "start_with_tunnel.py" 2>/dev/null || true
pkill -f "main.py" 2>/dev/null || true
pkill -f "cloudflared" 2>/dev/null || true
nohup setsid ./scripts/start_android.sh </dev/null >"$HOME/promo_robot/promo_robot.log" 2>&1 &
echo "PromoRobot iniciado em segundo plano!"
echo "Para ver o log: tail -f ~/promo_robot/promo_robot.log"
EOF
chmod +x "$HOME/iniciar.sh" scripts/start_android.sh

termux-wake-lock 2>/dev/null || true
nohup setsid ./scripts/start_android.sh </dev/null >"$HOME/promo_robot/promo_robot.log" 2>&1 &

sleep 14
echo "=== LOG DO ONEPLUS ==="
cat "$HOME/promo_robot/promo_robot.log"
