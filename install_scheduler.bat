@echo off
REM Cree 2 taches planifiees Windows (a lancer une fois, dans un terminal normal) :
REM   BRVM_Marche   : lun-ven 19:00  -> cours, communiques, documents PDF, dividendes
REM   BRVM_Actus    : tous les jours toutes les 3 h -> actualites (Sika + flux RSS)
REM   BRVM_Cours_Rattrapage : tous les jours 08:00 -> cours seulement (rattrape une collecte interrompue la veille ; sans effet si deja a jour)
REM   BRVM_Dividendes      : dimanche 20:00 -> avis de paiement de dividendes BRVM (collecte + controles + ecriture)
REM Le PC doit etre allume.
set HERE=%~dp0
schtasks /Create /F /TN "BRVM_Marche" /SC WEEKLY /D MON,TUE,WED,THU,FRI /ST 19:00 /TR "\"%HERE%run_daily.bat\" prices communiques docs bceao link macro dividends"
schtasks /Create /F /TN "BRVM_Actus" /SC HOURLY /MO 3 /TR "\"%HERE%run_daily.bat\" news rss link"
schtasks /Create /F /TN "BRVM_Cours_Rattrapage" /SC DAILY /ST 08:00 /TR "\"%HERE%run_daily.bat\" prices"
schtasks /Create /F /TN "BRVM_Dividendes" /SC WEEKLY /D SUN /ST 20:00 /TR "\"%HERE%run_dividendes.bat\""
REM Rattrapage : si le PC etait eteint a l'heure prevue, la tache part des qu'il se rallume.
powershell -NoProfile -Command "$s = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries; foreach ($n in 'BRVM_Marche','BRVM_Actus','BRVM_Cours_Rattrapage','BRVM_Dividendes') { Set-ScheduledTask -TaskName $n -Settings $s | Out-Null }"
echo.
echo Taches creees. Verifier : schtasks /Query /TN BRVM_Marche   ^|   Supprimer : schtasks /Delete /TN BRVM_Marche /F
