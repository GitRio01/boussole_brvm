@echo off
REM Dividendes (hebdomadaire) : avis de paiement BRVM -> controles d'echelle/rendement -> base. Journal dans logs\dividendes.log
cd /d "%~dp0"
if not exist logs mkdir logs
echo ===== %date% %time% ===== >> logs\dividendes.log
..\.venv\Scripts\python.exe -m scripts.collecter_dividendes_web >> logs\dividendes.log 2>&1
if errorlevel 1 (echo collecte BRVM en echec : extraction non lancee >> logs\dividendes.log & exit /b 1)
..\.venv\Scripts\python.exe -m scripts.extraire_dividendes --ecrire >> logs\dividendes.log 2>&1
