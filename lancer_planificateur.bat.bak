@echo off
rem Démarre le planificateur de la plateforme (collecte automatique). A lancer par le Planificateur de tâches Windows à l'ouverture de session.
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" ( set PY=".venv\Scripts\python.exe" ) else ( set PY=python )
%PY% -m scripts.planificateur
