"""OCR « tableau » : les colonnes d'un bilan scanné sont séparées par « ¦ » et le bilan est lisible par le lecteur d'états financiers."""
import io

import pytest

from app.collectors import ocr

pytestmark = pytest.mark.skipif(not ocr.ocr_available(), reason="Tesseract (fra) indisponible")


def test_ocr_table_keeps_columns_and_statement_parses():
    from PIL import Image, ImageDraw, ImageFont

    from app.collectors.financial_statements import parse_statement

    font = ImageFont.load_default(size=22)
    rows = [("BILAN AU 31 DECEMBRE 2012 (en milliers de francs CFA)",),
            ("Actif (net)", "Exercice 2012", "Exercice 2011", "Passif", "Exercice 2012", "Exercice 2011"),
            ("Immobilisations corporelles", "60 000", "55 000", "Capital", "10 000", "10 000"),
            ("Stocks", "40 000", "38 000", "Primes et reserves", "20 000", "18 000"),
            ("Creances", "50 000", "45 000", "Resultat de l'exercice", "5 000", "4 000"),
            ("Tresorerie actif", "50 000", "40 000", "Dettes financieres", "30 000", "28 000"),
            ("", "", "", "Passif circulant", "135 000", "118 000"),
            ("Total actif", "200 000", "178 000", "Total passif", "200 000", "178 000")]
    xs = [40, 420, 600, 800, 1200, 1380]
    img = Image.new("RGB", (1700, 60 + 45 * len(rows)), "white")
    draw = ImageDraw.Draw(img)
    for i, row in enumerate(rows):
        for j, cell in enumerate(row):
            draw.text((xs[j], 20 + 45 * i), cell, fill="black", font=font)
    text = ocr.ocr_image_table(img)
    assert " ¦ " in text
    res, why = parse_statement("Etats financiers - SHELL CI - Exercice 2012", text)
    assert res, why
    assert round(res["current"]["equity"]) == 35000
