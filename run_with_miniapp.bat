@echo off
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [PromoRobot] Criando ambiente virtual Python...
    python -m venv .venv
    .venv\Scripts\python.exe -m pip install -r requirements.txt
)

.venv\Scripts\python.exe scripts\start_with_tunnel.py
pause
