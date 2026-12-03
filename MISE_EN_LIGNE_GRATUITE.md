# Collecte automatique gratuite avec GitHub Actions

Deux workflows (dossier `.github/workflows/`) remplacent le planificateur de ton PC :

| Fichier | Quand (UTC = Abidjan) | Rôle |
|---|---|---|
| `collecte-direct.yml` | lun-ven 08:50 puis 14:40 | relevés toutes les 30 s de 09:00 à 15:30 ; la séance du jour est réécrite à chaque changement |
| `collecte-soir.yml` | lun-ven 17:05 | confirmation finale : cours officiels, actualités, communiqués, PDF, dividendes |

## Mise en place (une seule fois)

1. Crée un dépôt GitHub **public** (minutes gratuites illimitées) dont la racine est le dossier `platform_brvm_ia`.
2. Vérifie que `.env` n'est pas publié : il est dans `.gitignore`, `git status` ne doit pas le lister.
3. Dépôt > Settings > Secrets and variables > Actions > New repository secret :
   nom `DATABASE_URL`, valeur = la chaîne de connexion Supabase (celle de ton `.env`).
4. Onglet Actions : active les workflows, puis lance « Collecte du soir » avec Run workflow pour tester.
5. Arrête `lancer_planificateur.bat` sur ton PC (sinon la collecte se fait deux fois ; sans gravité, les lignes identiques ne sont pas réécrites).

## À savoir

- GitHub peut retarder un lancement planifié de 10 à 30 minutes aux heures chargées.
- Un dépôt sans activité pendant 60 jours voit ses workflows planifiés désactivés : un simple commit les réactive.
- Si Sika bloque les adresses de GitHub, le journal du job le montrera (« aucune cotation trouvée ») : il faudrait alors un autre hébergeur.
- Cela ne remplace pas l'hébergement de l'API et du site (Render, Vercel…).
