@echo off
cd /d "%~dp0"
if not exist logs mkdir logs
echo ===== %date% %time% ===== > logs\taches.txt
for %%T in (BRVM_Marche BRVM_Actus BRVM_Cours_Rattrapage BRVM_Dividendes) do (
  echo --- %%T >> logs\taches.txt
  schtasks /Query /TN %%T /FO LIST /V >> logs\taches.txt 2>&1
)
