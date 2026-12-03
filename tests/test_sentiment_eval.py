import pytest

from app.nlp.evaluation import evaluate, normalize_label, score_to_label


def test_normalize_label():
    assert normalize_label(" Positif ") == "positif" and normalize_label("NÉGATIF") == "negatif"
    assert normalize_label("négatif") == "negatif" and normalize_label("") is None and normalize_label("?") is None


def test_score_to_label_threshold():
    assert score_to_label(0.3) == "positif" and score_to_label(-0.3) == "negatif" and score_to_label(0.02) == "neutre"


def test_evaluate_perfect_and_confusion():
    t = ["positif", "negatif", "neutre", "neutre"]
    r = evaluate(t, t)
    assert r["accuracy"] == 1 and r["f1_macro"] == 1
    r = evaluate(t, ["positif", "positif", "neutre", "neutre"])
    assert r["confusion"]["negatif"]["positif"] == 1 and r["accuracy"] == 0.75
    assert r["baseline_majoritaire"] == 0.5


def test_evaluate_rejects_bad_input():
    with pytest.raises(ValueError):
        evaluate([], [])
