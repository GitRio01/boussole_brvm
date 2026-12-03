"""Évalue un score de sentiment contre des étiquettes humaines (positif / neutre / négatif)."""
from __future__ import annotations

from collections import Counter

LABELS = ("negatif", "neutre", "positif")
_ALIASES = {"négatif": "negatif", "negatif": "negatif", "-1": "negatif", "neg": "negatif", "n": "negatif",
            "neutre": "neutre", "0": "neutre", "neu": "neutre",
            "positif": "positif", "+1": "positif", "1": "positif", "pos": "positif", "p": "positif"}


def normalize_label(value) -> str | None:
    """« Positif », « positif » , « +1 »... -> 'positif'. None si vide ou inconnu."""
    if value is None:
        return None
    return _ALIASES.get(str(value).strip().lower())


def score_to_label(score: float, threshold: float = 0.05) -> str:
    return "positif" if score > threshold else "negatif" if score < -threshold else "neutre"


def evaluate(y_true: list[str], y_pred: list[str]) -> dict:
    """Exactitude, F1 par classe, F1 macro, matrice de confusion (lignes = vrai, colonnes = prédit)."""
    n = len(y_true)
    if n == 0 or n != len(y_pred):
        raise ValueError("listes vides ou de tailles différentes")
    matrix = {t: {p: 0 for p in LABELS} for t in LABELS}
    for t, p in zip(y_true, y_pred):
        matrix[t][p] += 1
    f1 = {}
    for c in LABELS:
        tp = matrix[c][c]
        fp = sum(matrix[t][c] for t in LABELS if t != c)
        fn = sum(matrix[c][p] for p in LABELS if p != c)
        f1[c] = 2 * tp / (2 * tp + fp + fn) if (2 * tp + fp + fn) else 0.0
    support = Counter(y_true)
    present = [c for c in LABELS if support[c]]
    return {"n": n, "accuracy": sum(matrix[c][c] for c in LABELS) / n, "f1": f1,
            "f1_macro": sum(f1[c] for c in present) / len(present), "confusion": matrix,
            "baseline_majoritaire": max(support.values()) / n}
