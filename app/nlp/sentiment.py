"""Analyse de sentiment (baseline lexicale, sans dépendance lourde).

Le socle de départ levait `NotImplementedError`. On branche ici la méthode déjà validée dans le
notebook de text mining (lexique financier français, score (P-N)/(P+N+1)), améliorée par une
gestion simple de la négation (« pas de hausse » ne compte plus comme positif).

C'est une BASELINE : elle sert de point de comparaison. Un modèle Transformers français
(étape 4) devra la battre sur un échantillon annoté pour la remplacer. Le nom de la méthode est
stocké avec chaque score (`sentiment_model`) pour pouvoir comparer les versions.
"""
from __future__ import annotations

import re
import unicodedata

SENTIMENT_MODEL = "lexique_fr_v1"

LEX_POS = {
    "hausse", "hausses", "progression", "croissance", "benefice", "benefices", "record", "succes",
    "gain", "gains", "amelioration", "positif", "positive", "excedent", "augmentation", "fort",
    "dividende", "dividendes", "rebond", "reprise", "solide", "expansion", "performance",
    "performances", "accord", "financement", "essor", "redressement", "rentabilite",
    "resilience", "optimisme", "confiance", "acceleration", "profit", "profits",
}
LEX_NEG = {
    "baisse", "baisses", "recul", "perte", "pertes", "deficit", "crise", "chute", "penurie",
    "tension", "tensions", "risque", "risques", "faillite", "ralentissement", "contraction",
    "faible", "inflation", "dette", "surcouts", "difficulte", "difficultes", "pression",
    "menace", "menacent", "suspension", "radiation", "defaut", "sanction", "fraude", "conflit",
    "incertitude", "degradation", "negatif", "negative", "choc", "retard",
}
NEGATIONS = {"pas", "sans", "aucun", "aucune", "ni", "non", "jamais"}
_TOKEN = re.compile(r"[a-z]+")


def _strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")


def score_sentiment(text: str | None) -> float:
    """Score dans [-1, +1] : -1 très négatif, 0 neutre, +1 très positif."""
    if not text:
        return 0.0
    tokens = _TOKEN.findall(_strip_accents(str(text).lower()))
    pos = neg = 0
    for i, tok in enumerate(tokens):
        if tok not in LEX_POS and tok not in LEX_NEG:
            continue
        # Négation dans les 2 mots précédents -> la polarité s'inverse.
        negated = any(t in NEGATIONS for t in tokens[max(0, i - 2): i])
        is_pos = tok in LEX_POS
        if is_pos != negated:
            pos += 1
        else:
            neg += 1
    return (pos - neg) / (pos + neg + 1)  # +1 au dénominateur : un seul mot ne donne pas ±1
