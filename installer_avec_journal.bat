@echo off
cd /d "%~dp0"
if not exist logs mkdir logs
call install_scheduler.bat > logs\install.txt 2>&1
echo code retour : %errorlevel% >> logs\install.txt
