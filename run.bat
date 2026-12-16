@echo off
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [PromoRobot] Criando ambiente virtual Python...
    python -m venv .venv
    if errorlevel 1 (
        echo ERRO: Nao foi possivel executar 'python'. Verifique se o Python esta instalado.
        pause
        exit /b 1
    )
    echo [PromoRobot] Instalando dependencias...
    .venv\Scripts\python.exe -m pip install -r requirements.txt
)

if not exist ".env" (
    copy .env.example .env >nul
    echo.
    echo [PromoRobot] Arquivo .env criado a partir de .env.example!
    echo Abra o arquivo .env e coloque o seu BOT_TOKEN do @BotFather antes de usar no Telegram.
    echo.
)

echo [PromoRobot] Iniciando servidor e bot...
.venv\Scripts\python.exe main.py
pause
