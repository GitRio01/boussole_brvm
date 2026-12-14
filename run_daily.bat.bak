@echo off
REM Collecte quotidienne : %1 = etapes (defaut : toutes). Journal dans logs\collecte.log
cd /d "%~dp0"
if not exist logs mkdir logs
set STEPS=%*
if "%STEPS%"=="" (set ARGS=) else (set ARGS=--steps %STEPS%)
echo ===== %date% %time% ===== >> logs\collecte.log
..\.venv\Scripts\python.exe -m scripts.collect_daily %ARGS% >> logs\collecte.log 2>&1
