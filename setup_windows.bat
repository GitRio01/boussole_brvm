@echo off
REM Installe les dépendances dans le .venv existant (dossier parent) puis lance le diagnostic.
REM Double-clic ou depuis cmd.exe. N'active pas l'environnement : on appelle directement son python.
setlocal
set "PY=%~dp0..\.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo [ERREUR] %PY% introuvable. Creez l'environnement :  py -m venv ..\.venv
  exit /b 1
)
cd /d "%~dp0"
if not exist ".env" (
  copy ".env.example" ".env" >nul
  echo .env cree a partir de .env.example : EDITEZ DATABASE_URL avant de continuer.
)
"%PY%" -m pip install --upgrade pip
"%PY%" -m pip install -r requirements.txt
"%PY%" -m scripts.check_env
endlocal
