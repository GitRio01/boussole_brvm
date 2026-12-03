# Plateforme IA BRVM — Étapes 1 et 2 : socle + collecte Richbourse

Projet : `brvm_prediction\platform_brvm_ia`. Utilise le `.venv` du dossier parent (`brvm_prediction\.venv`).

## Ce qui est fait à l'étape 1
| Brique | État |
|---|---|
| Base PostgreSQL (instruments, cours, articles, indicateurs macro, historique des modèles) | ✔ |
| Import des CSV existants (72 402 cours, 51 instruments, 70 articles) — rejouable sans doublon | ✔ |
| Contrôle qualité des données (rapport de rejets / alertes) | ✔ |
| Indicateurs techniques sans fuite du futur | ✔ |
| Sentiment lexical français avec négation | ✔ |
| Prévision : baselines + XGBoost, validation temporelle, intervalle à 90 % calibré | ✔ |
| API FastAPI : `/health`, `/stocks`, `/stocks/{ticker}/history`, `/news`, `/predict/{ticker}` | ✔ |
| Collecteur Richbourse (cours + fractionnements), collecte incrémentale `scripts.collect_daily` | ✔ Étape 2 — **non testé en ligne** (voir ci-dessous) |
| Ajustement des fractionnements (table `corporate_actions`, `app/pipeline/adjust.py`) | ✔ Étape 2 |
| Collecteur Sika Finance | En attente d'un échantillon de page (stub) ; flux RSS fonctionnel |
| Association article → titre, front React, planification | Étapes 4 / 7 / 8 |

## Existant : repris / corrigé
| Existant | Décision |
|---|---|
| `.venv`, `data/raw/*.csv`, règles de nettoyage (date ISO, indices BRVM, doublons, close>0) | **Repris** |
| `pandas<3` (bloquait Python 3.14), `psycopg2` | **Corrigé** : `requirements.txt` souple, `psycopg` v3 |
| Prévision du *niveau* du cours (fuite, aucun benchmark, pas d'intervalle) | **Refait** : cible = rendement log à h séances, `TimeSeriesSplit(gap=h)`, baselines, modèle retenu seulement s'il bat la marche aléatoire, intervalle calibré |
| `/predict` renvoyait 501 | **Fonctionnel** |
| Upsert uniquement SQLite | **Corrigé** : PostgreSQL et SQLite |
| Absence de tests | **31 tests** pytest |

## Installation (Windows, cmd.exe)
1. **PostgreSQL** (pgAdmin / SQL Shell `psql -U postgres`) :
   ```sql
   CREATE USER brvm_user WITH PASSWORD 'votre_mot_de_passe';
   CREATE DATABASE brvm_ia OWNER brvm_user ENCODING 'UTF8';
   ```
   (Alternative : base Supabase gratuite — coller son URI dans `DATABASE_URL`.)
2. Dans `platform_brvm_ia` : `setup_windows.bat` (crée `.env`, installe les dépendances dans `..\.venv`). Éditer `.env` : `DATABASE_URL=postgresql://brvm_user:votre_mot_de_passe@localhost:5432/brvm_ia`.
3. Commandes (depuis `platform_brvm_ia`) :
   ```bat
   ..\.venv\Scripts\python.exe -m scripts.check_env
   ..\.venv\Scripts\python.exe -m scripts.init_db
   ..\.venv\Scripts\python.exe -m scripts.import_history --news
   ..\.venv\Scripts\python.exe -m app.ml.train --ticker SNTS.SN --horizon 5
   run_api.bat
   ```
   Documentation interactive : http://127.0.0.1:8000/docs
4. Tests : `..\.venv\Scripts\python.exe -m pytest`

## Étape 2 : collecte et fractionnements
Découverte à l'audit : **SNTS.SN a été fractionnée 10 pour 1 le 26/10/2026** (cours ~44 700 → ~4 040). Sans ajustement, un modèle verrait un rendement de -90 %. L'entraînement et `/predict` utilisent donc l'historique ajusté.
```bat
..\.venv\Scripts\python.exe -m scripts.add_action --ticker SNTS.SN --date 2026-10-26 --ratio 10
..\.venv\Scripts\python.exe -m scripts.collect_daily --tickers SNTS.SN --dry-run --save-html data\html_debug
..\.venv\Scripts\python.exe -m scripts.collect_daily --all
```
- Richbourse expose le cours de clôture et le volume (pas d'open/high/low). On stocke le cours *normal* (brut) ; l'ajustement se fait à la lecture.
- Le parseur a été écrit d'après la structure publique auditée (colonnes, formats, URL `/common/variation/historique/{CODE}?page=N`) et testé sur du HTML reproduisant cette structure, mais **pas contre le site en direct** (réseau bloqué côté développement). Premier essai conseillé : `--dry-run --save-html`. Si « aucun tableau reconnu », envoyer le fichier HTML sauvegardé.
- Vérifier les conditions d'usage de Richbourse avant une collecte régulière ; `robots.txt` est respecté automatiquement.

## Historique complet : Sika + Richbourse
```bat
..\.venv\Scripts\python.exe -m scripts.download_sika_history --tickers SNTS --refresh   # SNTS : le cache partiel du test est à refaire
..\.venv\Scripts\python.exe -m scripts.merge_sources
..\.venv\Scripts\python.exe -m scripts.import_history --csv ..\data\raw\brvm_historique_fusionne.csv --replace
```
- **Base de prix = « Cours Ajusté » de Richbourse.** Sika n'ajuste pas toujours les opérations sur titres (ex. ONTBF : fractionnement 2 pour 1 de fév. 2018 vu comme −50 %), Richbourse les traite de façon homogène. Pour chaque séance commune, la clôture est celle de Richbourse et l'open/high/low de Sika est recalé dans les mêmes proportions ; avant Sika (avant 2007), seule la clôture existe (open/high/low vides). Le `Close` Sika d'origine reste dans la colonne `close_sika`.
- `--replace` vide d'abord cours **et fractionnements** des titres du fichier : la série fusionnée est déjà ajustée, y réappliquer `corporate_actions` doublerait la correction (ex. SNTS).
- Si un nouveau fractionnement survient : retélécharger l'historique (`--refresh`), refusionner, ré-importer avec `--replace`.
- Lire `data\raw\rapport_fusion.csv` : accord des clôtures, raccord `k`, sauts suspects par titre.

## Lecture des résultats
Sur les données réelles testées (SNTS.SN, SGBC.CI, horizon 5 séances), XGBoost **ne bat pas** la marche aléatoire : la plateforme retient donc la baseline et l'indique (`skill_vs_naive` < 0). C'est un résultat attendu sur un marché peu liquide (~30 % de séances sans variation), pas un bug. L'intervalle à 90 % couvre 80–90 % hors échantillon.
`directional_accuracy` de la baseline « naïve » n'est pas significative (elle prédit « pas de mouvement »).

## Limites connues
- `/news/{ticker}` reste vide tant que l'association article → titre (étape 4) n'est pas faite.
- FTSC.CI : baisse de 42 % le 26/09/2025, ratio non entier (≠ fractionnement) : signalée par `detect_jump_candidates`, non corrigée (à vérifier : détachement, erreur de source ?).
- `variation` stockée = variation brute ; elle est fausse le jour d'un fractionnement (les modèles utilisent les cours ajustés, pas ce champ).

## Étape suivante
Étape 3 : indicateurs macro (BCEAO…) et collecte Sika Finance (sur échantillon de page), puis étape 4 (association articles ↔ titres).
