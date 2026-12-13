@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Instalando a Ponte Arbel3D ===
where py >nul 2>nul || (echo Instalando o Python 3.13... & winget install -e --id Python.Python.3.13 --accept-package-agreements --accept-source-agreements)
py -3.13 -m venv .venv || (echo Nao achei o Python 3.13. Instale em python.org e rode de novo. & pause & exit /b 1)
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt
if not exist kobra-x-mcp (
  echo Baixando o modulo da Kobra X...
  powershell -NoProfile -Command "Invoke-WebRequest https://github.com/fralapo/kobra-x-mcp/archive/f750ad7babd57488a4154a5780cf73a43a718cd8.zip -OutFile kobra.zip; Expand-Archive kobra.zip -DestinationPath . -Force; Rename-Item kobra-x-mcp-f750ad7babd57488a4154a5780cf73a43a718cd8 kobra-x-mcp; Remove-Item kobra.zip"
)
.venv\Scripts\python -m pip install -r kobra-x-mcp\requirements.lock
if not exist modelos mkdir modelos
if not exist config.json copy config.exemplo.json config.json
echo.
echo Pronto! Agora: 1) coloque a chave arbel3d-chave.json nesta pasta  2) edite o config.json  3) rode testar.bat
pause
