#!/data/data/com.termux/files/usr/bin/bash
set -e

echo "=== [PromoRobot] Preparando ambiente no Termux (Android) ==="

# 1. Evita o Android suspender o Termux
termux-wake-lock || true

# 2. Atualiza repositórios e instala Python, cloudflared e bibliotecas compiladas
pkg update -y
pkg install -y python cloudflared git openssl libffi clang rust binutils || pkg install -y python cloudflared git openssl libffi

# Tenta instalar pacotes Python pesados já compilados pelo repositório do Termux (evita compilar do zero)
pkg install -y python-pydantic-core python-cryptography || true

# 3. Copia projeto de /sdcard/Download/promo_robot para a memória interna do Termux
SRC_DIR="/sdcard/Download/promo_robot"
DST_DIR="$HOME/promo_robot"

if [ ! -d "$SRC_DIR" ]; then
    echo "ERRO: Pasta $SRC_DIR nao encontrada. Rode primeiro o envio pelo PC ou termux-setup-storage."
    exit 1
fi

mkdir -p "$DST_DIR"
cp -rf "$SRC_DIR/." "$DST_DIR/"
cd "$DST_DIR"

# 4. Cria ambiente virtual herdando pacotes compilados do Termux
if [ ! -d ".venv" ]; then
    python -m venv --system-site-packages .venv
fi

.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt

chmod +x scripts/start_android.sh

echo ""
echo "=== [PromoRobot] Instalacao concluida com sucesso! ==="
echo "Para iniciar agora, execute:"
echo "  cd ~/promo_robot && ./scripts/start_android.sh"
