# Boussole BRVM

Prévision (avec intervalle d'incertitude), alertes de publication et suivi des cours de la BRVM.
Pile : FastAPI + SQLAlchemy + PostgreSQL (Supabase) · XGBoost / Prophet · React (Vite).

Projet : `brvm_prediction\platform_brvm_ia`. Il utilise le `.venv` du dossier parent (`brvm_prediction\.venv`).
Toutes les commandes se lancent depuis `platform_brvm_ia`, dans PowerShell.

## 1. Ce que la plateforme conclut (à lire avant d'utiliser une prévision)

Résultats mesurés sur les données réelles (validation walk-forward, comparaison à « le cours ne bouge pas ») :

- **Aucun modèle ne bat « le cours ne bouge pas » à 5 séances** : ni XGBoost, ni Prophet, ni les variables de texte
  ou macro (BCEAO), sur le rendement comme sur l'amplitude. La BRVM est peu liquide : le cours d'hier prédit très bien celui
  de demain.
- **Ce que la plateforme affiche donc** : un intervalle d'incertitude à 90 %, calibré sur les erreurs réelles. Si le modèle ne
  bat pas la référence, la valeur centrale est le dernier cours.
- **Les publications des sociétés (avis, convocations d'AG, communiqués, notations) annoncent des séances plus agitées** :
  après une publication, l'amplitude des variations d'un titre est ~1,20 fois celle d'avant (970 événements, 2018-2026,
  comparés à des dates tirées au hasard). Pas de direction fiable. L'intervalle est élargi de 20 % pendant 7 jours.
- **Au niveau des indices (BRVM Composite, BRVM 30)**, aucun effet détectable des publications.
- Les articles de presse ne couvrent que 2026 (837 sur 856) : on ne peut pas mesurer leur effet sur l'historique.

Une prévision est une projection indicative, pas un conseil d'investissement.

## 2. Installation (une seule fois)

1. **Base** : base Supabase (coller son URI dans `DATABASE_URL`) ou PostgreSQL local :
   ```sql
   CREATE USER brvm_user WITH PASSWORD 'votre_mot_de_passe';
   CREATE DATABASE brvm_ia OWNER brvm_user ENCODING 'UTF8';
   ```
2. `.\setup_windows.bat` crée `.env` et installe les dépendances dans `..\.venv`. Éditer `.env` :
   `DATABASE_URL=postgresql://brvm_user:votre_mot_de_passe@localhost:5432/brvm_ia`
3. Initialiser :
   ```powershell
   ..\.venv\Scripts\python.exe -m scripts.check_env
   ..\.venv\Scripts\python.exe -m scripts.init_db
   ```
4. Modèle optionnel (Prophet) : `..\.venv\Scripts\python.exe -m pip install -r requirements-ml.txt`
5. **Node.js** (pour l'interface React) : https://nodejs.org (version LTS).

## 3. Charger l'historique (une seule fois)

Les cours viennent de Sika (historique, indices) et de Richbourse (« Cours Ajusté », base de référence des fractionnements).
```powershell
..\.venv\Scripts\python.exe -m scripts.download_sika_history
..\.venv\Scripts\python.exe -m scripts.merge_sources
..\.venv\Scripts\python.exe -m scripts.import_history --csv ..\data\raw\brvm_historique_fusionne.csv --replace
```
- `--replace` vide d'abord cours et fractionnements des titres du fichier : la série fusionnée est déjà ajustée.
- Si un nouveau fractionnement survient : `download_sika_history --tickers X --refresh`, `merge_sources`, puis `import_history --replace`.
- Lire `data\raw\rapport_fusion.csv` (accord des clôtures, sauts suspects par titre).

## 4. Collecte quotidienne

```powershell
..\.venv\Scripts\python.exe -m scripts.collect_daily --dry-run     # lit tout, n'écrit rien
..\.venv\Scripts\python.exe -m scripts.collect_daily               # collecte réelle
..\.venv\Scripts\python.exe -m scripts.check_collection            # les cours d'hier / d'aujourd'hui sont-ils arrivés ?
.\install_scheduler.bat                                            # planification Windows (une seule fois)
```

| Étape | Source | Table |
|---|---|---|
| `prices` | API Sika (séances après la dernière date en base) | `cours_marche` |
| `news` | Sika Finance, actualités | `articles_actualites` |
| `rss` | Financial Afrik, Agence Ecofin (variable `RSS_FEEDS`) | `articles_actualites` |
| `communiques` | Sika, communiqués des sociétés (PDF) | `documents` |
| `docs` | brvm.org : BOC, avis, bulletins, annonces des émetteurs (PDF) | `documents` |
| `bceao` | BCEAO : taux directeurs, marché interbancaire (PDF) | `documents` |
| `link` | rattache articles et documents aux titres (`app/nlp/companies.py`) | `mentions_textuelles` |
| `macro` | lit les PDF BCEAO déjà collectés | `observations_macro` |
| `dividendes` | Sika, dividendes par exercice | `dividendes` |

- **Planification** (`install_scheduler.bat`) : `BRVM_Marche` en semaine à 19:00 (cours, communiqués, documents, BCEAO,
  liaison, macro, dividendes) et `BRVM_Actus` toutes les 3 h (actualités). Le PC doit être allumé ; les tâches manquées
  repartent dès qu'il se rallume (`StartWhenAvailable`). Vérifier : `schtasks /Query /TN BRVM_Marche`.
- **La séance du jour ne se collecte qu'après la clôture** : avant, les cours sont partiels. Relancer
  `collect_daily --steps prices` le soir si la tâche de 19:00 n'a pas tourné.
- Une étape en erreur n'arrête pas les autres ; tout est journalisé dans `journal_collecte` (ok / partiel / erreur).
  Relancer ne crée aucun doublon. `check_collection` affiche la dernière exécution de chaque étape.
- Rattrapage de documents : `--steps docs --doc-pages 20 --doc-max-new 500`.
- Si Sika a ajusté un titre (fractionnement), `prices` n'ajoute rien pour lui et l'indique (« BASE MODIFIÉE ») : refaire le
  point 3 pour ce titre.
- Respecter les conditions d'utilisation et `robots.txt` de chaque site ; Richbourse bloque les robots (collecte manuelle).

## 5. Entraîner les modèles de prévision

```powershell
..\.venv\Scripts\python.exe -m scripts.train_all                     # tous les titres et indices, horizon 5 séances
..\.venv\Scripts\python.exe -m scripts.train_all --horizon 20        # un mois
..\.venv\Scripts\python.exe -m scripts.train_all --tickers SNTS.SN BRVMC
```
Le tableau affiche pour chaque titre le modèle retenu (`xgboost` seulement s'il bat « le cours ne bouge pas » ET que l'écart est
significatif, test t > 2,5 ; sinon `naive`), son gain (« skill »), ce test t et la couverture réelle de l'intervalle à 90 %
(elle doit être proche de 90 % ; en dessous de 80 %, l'interface le signale). Les titres trop récents
ou trop peu échangés sont ignorés. À relancer après chaque collecte importante (par exemple chaque week-end).

## 6. Lancer l'application

Terminal 1, l'API (http://127.0.0.1:8000, documentation : `/docs`) :
```powershell
.\run_api.bat
```
Terminal 2, l'interface (http://localhost:5173) :
```powershell
cd frontend
npm install          # la première fois seulement
npm run dev
```
L'adresse de l'API se change dans `frontend\.env` (modèle : `.env.example`).

**Interface** : liste des titres et indices avec leur variation ; fiche par titre (graphique des 120 dernières séances, cône de
prévision à 90 %, publications des 30 derniers jours, actualités, limites) ; onglet « Bilan » (combien de modèles battent le
dernier cours).

**Routes de l'API**

| Route | Rôle |
|---|---|
| `/health` | santé du service et de la base |
| `/stocks`, `/stocks/{ticker}/history` | titres avec dernier cours ; historique |
| `/news`, `/news/{ticker}` | actualités |
| `/predict/{ticker}?horizon=5` | prévision et intervalle à 90 % ; intervalle élargi de 20 % si la société a publié ces 7 derniers jours ; indique si la valeur centrale est le dernier cours |
| `/alerts?days=7&ticker=` | publications récentes de sociétés |
| `/evaluation?horizon=5` | dernier entraînement de chaque titre, gain par rapport à la référence |

## 7. Analyses (étape 4 et 5)

| Commande | Question |
|---|---|
| `scripts.text_coverage` | combien de texte par année, et combien lié à un titre ? |
| `scripts.link_tickers --report` | recalcule la liaison texte → titre et liste les non-liés |
| `scripts.evaluate_sentiment` | précision du sentiment sur l'échantillon étiqueté à la main |
| `scripts.event_study --from-year 2018 --match annee` | un titre s'agite-t-il après une publication ? (`--match mois` : comparaison au même mois) |
| `scripts.event_study_index` | même question sur BRVM Composite et BRVM 30 |
| `scripts.compare_features --set alt\|focus\|market --target rendement\|volatilite` | les variables texte / macro améliorent-elles la prévision ? |
| `scripts.benchmark_models --top 8` | XGBoost, Prophet contre « le cours ne bouge pas » (`--step 40` : plus rapide) |

« skill » = 1 − RMSE(modèle) / RMSE(le cours ne bouge pas) ; > 0 : meilleur. Les p-valeurs de l'étude d'événements comparent
à des dates tirées au hasard la même année ; avec une douzaine de groupes testés, ne retenir que p < 0,005.

## 8. Tests

```powershell
..\.venv\Scripts\python.exe -m pytest
```
130 tests (collecte, parsing BCEAO, liaison, variables, modèles, étude d'événements, API).

## 9. Dépannage

- **« SSL connection has been closed unexpectedly »** : Supabase coupe les connexions inactives. Les scripts ouvrent des sessions
  courtes avec reprise automatique ; relancer suffit. Pour une très longue commande, la relancer en plusieurs fois.
- **Prévision « Aucun modèle entraîné »** : lancer `scripts.train_all`.
- **« API injoignable » dans l'interface** : lancer `run_api.bat` ; vérifier `VITE_API_URL` et `CORS_ORIGINS` dans `.env`.
- **Cours manquants pour un jour** : `scripts.check_collection`, puis `collect_daily --steps prices`. Un jour sans aucun cours
  peut être férié.
- **Une étape reste « en_cours » dans `journal_collecte`** : elle a été interrompue ; elle repart à la prochaine exécution.
- **Windows bloque une DLL (scikit-learn)** : réinstaller le paquet avec `pip install --force-reinstall scikit-learn`.

## 10. Limites connues

- Un seul horizon testé en profondeur (5 séances). Le classement des titres, l'horizon d'un mois et la direction seule n'ont
  pas été testés.
- Le test de prévision sur le BRVM 30 échoue (« 0 échantillon », cause non vérifiée) ; l'indice n'existe en base que depuis 2023.
- Environ 826 lignes de PDF BCEAO (2019-2023, mises en page éclatées) sont volontairement ignorées.
- FTSC.CI : baisse de 42 % le 26/09/2025, ratio non entier (≠ fractionnement), signalée par `detect_jump_candidates`, non corrigée.
- `variation` stockée = variation brute, fausse le jour d'un fractionnement (les modèles utilisent les cours ajustés).
- Déploiement (étape 8) et synthèse finale d'évaluation (étape 6) restent à faire.

## Graphique, analyse technique et analyse fondamentale

Chaque fiche de titre affiche un graphique interactif (molette = zoom, glisser = déplacement, réticule avec valeurs) :
bougies ou ligne, moyennes mobiles 20/50/200, EMA 12/26, bandes de Bollinger, volume, RSI, MACD, repères d'événements
et cône de prévision. Sous le graphique, trois onglets :

- **Prévision** : intervalle à 90 % à 5, 20 ou 60 séances (voir « Limites »).
- **Analyse technique** : lecture de chaque indicateur à la dernière séance (tendance, élan, volatilité, volume, plus-haut/plus-bas),
  avec avertissement quand plus de 30 % des séances n'ont aucune variation.
- **Analyse fondamentale** : chiffre d'affaires (PNB pour les banques), résultat net, BNPA, dividende sur 5 exercices (source : fiche
  société de Sika Finance), puis marge nette, croissance, payout, PER, rendement et capitalisation recalculés avec le cours de la base.

Première mise en place des chiffres financiers (une seule fois, puis une fois par semaine ou après les publications annuelles) :

```
..\.venv\Scripts\python.exe -m scripts.init_db                              # crée la table etats_financiers_sika
..\.venv\Scripts\python.exe -m scripts.collect_daily --steps financials     # lit la fiche de chaque action
```

L'étape `financials` n'est volontairement pas dans la collecte quotidienne : les comptes ne changent qu'une fois par an.
Avec Supabase, activer ensuite la sécurité par ligne sur la nouvelle table, comme pour les autres.

### Bilan, ROE et endettement (états financiers PDF)

Les états financiers sont publiés sur brvm.org (une page par société, avec le PDF). La plateforme les télécharge, lit
total actif, capitaux propres, dettes financières, trésorerie et résultat net (colonnes N et N-1), puis calcule ROE, ROA,
autonomie financière, levier et dette / capitaux propres.

```
..\.venv\Scripts\python.exe -m scripts.init_db                                                        # crée la table bilans
..\.venv\Scripts\python.exe -m scripts.collect_daily --steps etats_financiers --doc-pages 120 --doc-max-new 2000   # premier chargement (long)
..\.venv\Scripts\python.exe -m scripts.parse_financial_statements                                      # relit, enregistre, affiche le bilan de la lecture
..\.venv\Scripts\python.exe -m scripts.parse_financial_statements --ticker SCRC.CI                     # un titre, avec les lignes sources
```

Ensuite, l'étape `etats_financiers` suffit (nouveaux états, avril à juin surtout). Les chiffres sont recoupés avec ceux de Sika
(résultat net) : un écart de plus de 10 % est signalé par un « ! » dans la table. Les états semestriels sont ignorés ;
les PDF scannés demandent l'OCR (`scripts.ocr_pending`). Une banque n'a pas de dettes financières au sens SYSCOHADA : seuls
ROE, ROA et autonomie sont calculés.

Sécurité Supabase : `scripts/enable_rls.sql` (à coller dans l'éditeur SQL) active la sécurité par ligne sur toutes les tables.
Non disponibles : flux de trésorerie, ratios de liquidité.
