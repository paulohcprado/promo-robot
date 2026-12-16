"""
Inicia um túnel HTTPS gratuito (Cloudflare Quick Tunnel) apontando para o Mini App local,
atualiza WEBAPP_URL automaticamente no .env e executa o PromoRobot (main.py).
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT_DIR / ".env"
URL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com", re.IGNORECASE)


def find_cloudflared() -> str | None:
    local_bin = ROOT_DIR / "tools" / "cloudflared.exe"
    if local_bin.is_file():
        return str(local_bin)
    found = shutil.which("cloudflared")
    if found:
        return found
    candidates = [
        r"C:\Program Files (x86)\cloudflared\cloudflared.exe",
        r"C:\Program Files\cloudflared\cloudflared.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Links\cloudflared.exe"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    return None


def update_env_webapp_url(url: str) -> None:
    if not ENV_FILE.exists():
        ENV_FILE.write_text(f"WEBAPP_URL={url}\n", encoding="utf-8")
        return
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines()
    replaced = False
    new_lines: list[str] = []
    for line in lines:
        if line.strip().startswith("WEBAPP_URL="):
            new_lines.append(f"WEBAPP_URL={url}")
            replaced = True
        else:
            new_lines.append(line)
    if not replaced:
        new_lines.append(f"WEBAPP_URL={url}")
    ENV_FILE.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


def main() -> None:
    cf = find_cloudflared()
    if not cf:
        print("ERRO: cloudflared não encontrado. Instale com:")
        print("  winget install Cloudflare.cloudflared")
        sys.exit(1)

    port = os.getenv("WEB_PORT", "8000")
    print(f"[PromoRobot] Abrindo túnel HTTPS gratuito (HTTP/2) para http://127.0.0.1:{port} ...", flush=True)

    tunnel_proc = subprocess.Popen(
        [
            cf,
            "tunnel",
            "--url",
            f"http://127.0.0.1:{port}",
            "--protocol",
            "http2",
            "--no-autoupdate",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )

    found_event = threading.Event()
    registered_event = threading.Event()
    public_url_holder: dict[str, str | None] = {"url": None}

    def _drain_tunnel_output() -> None:
        """Continua lendo stdout/stderr do cloudflared o tempo todo para o pipe nunca travar."""
        assert tunnel_proc.stdout is not None
        for line in tunnel_proc.stdout:
            if public_url_holder["url"] is None:
                match = URL_RE.search(line)
                if match:
                    public_url_holder["url"] = match.group(0)
                    found_event.set()
            if "Registered tunnel connection" in line:
                registered_event.set()

    drain_thread = threading.Thread(target=_drain_tunnel_output, daemon=True)
    drain_thread.start()

    if not found_event.wait(timeout=30) or not public_url_holder["url"]:
        print("ERRO: Não foi possível obter a URL HTTPS do Cloudflare Tunnel.", flush=True)
        tunnel_proc.terminate()
        sys.exit(1)

    # Aguarda até 10s a conexão do túnel registrar na borda da Cloudflare
    registered_event.wait(timeout=10)
    public_url = public_url_holder["url"]

    print(f"[PromoRobot] Túnel HTTPS ativo e conectado: {public_url}", flush=True)
    update_env_webapp_url(public_url)
    print("[PromoRobot] WEBAPP_URL atualizado automaticamente no .env!", flush=True)
    print("[PromoRobot] Iniciando bot + Mini App...\n", flush=True)

    python_exe = str(ROOT_DIR / ".venv" / "Scripts" / "python.exe")
    if not os.path.isfile(python_exe):
        unix_py = str(ROOT_DIR / ".venv" / "bin" / "python")
        python_exe = unix_py if os.path.isfile(unix_py) else sys.executable

    bot_proc = subprocess.Popen([python_exe, str(ROOT_DIR / "main.py")], cwd=str(ROOT_DIR))
    try:
        bot_proc.wait()
    except KeyboardInterrupt:
        print("\n[PromoRobot] Encerrando bot e túnel...", flush=True)
    finally:
        if bot_proc.poll() is None:
            bot_proc.terminate()
        if tunnel_proc.poll() is None:
            tunnel_proc.terminate()


if __name__ == "__main__":
    main()
