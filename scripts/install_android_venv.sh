#!/data/data/com.termux/files/usr/bin/bash
set -e

export HOME=/data/data/com.termux/files/home
export PREFIX=/data/data/com.termux/files/usr
export PATH="$PREFIX/bin:$PATH"
export TMPDIR="$PREFIX/tmp"
export DEBIAN_FRONTEND=noninteractive
export ANDROID_API_LEVEL=24

cd "$HOME/promo_robot"

# Tenta instalar rust/binutils e pacotes pré-compilados se disponíveis
apt-get -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold install -y rust binutils

# Cria requirements enxuto para Android (uvicorn sem [standard] evita compilar watchfiles/httptools)
sed 's/uvicorn\[standard\]/uvicorn/g' requirements.txt > requirements_android.txt

if [ ! -d ".venv" ]; then
    python -m venv --system-site-packages .venv
fi

.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements_android.txt

chmod +x scripts/start_android.sh scripts/setup_termux.sh

# Roda pytest no próprio OnePlus para validar!
.venv/bin/python -m pytest -q tests

echo "=== ANDROID_VENV_READY ==="
