@echo off
REM Lance l'API sur http://127.0.0.1:8000  (documentation : /docs)
setlocal
cd /d "%~dp0"
"%~dp0..\.venv\Scripts\python.exe" -m uvicorn app.main:app --reload --port 8000
endlocal
