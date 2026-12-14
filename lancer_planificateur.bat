@echo off
rem D??marre le planificateur de la plateforme (collecte automatique). A lancer par le Planificateur de t??ches Windows ?? l'ouverture de session.
cd /d "%~dp0"
set PY="D:\IDSI-M2\_envs\shared\Scripts\python.exe"
%PY% -m scripts.planificateur

