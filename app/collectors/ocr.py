"""OCR des PDF scannés (PyMuPDF pour rendre les pages + Tesseract via pytesseract, langue française).

Installation (une fois) :
  1. pip install pymupdf pytesseract pillow
  2. Installer Tesseract (Windows : https://github.com/UB-Mannheim/tesseract/wiki) en cochant la langue
     « French » ; si `tesseract` n'est pas dans le PATH, renseigner TESSERACT_CMD dans .env
     (ex. C:\\Program Files\\Tesseract-OCR\\tesseract.exe).
Même approche que Scraper_brvm_v3_OCR.ipynb, améliorée : 300 dpi, niveaux de gris + contraste, plusieurs modes de
segmentation (--psm 6, 4, 3, 11) ; on garde pour chaque page le résultat de meilleure qualité (voir text_quality).
"""
from __future__ import annotations

import io
import logging
import re

from app.config import settings

log = logging.getLogger(__name__)
_CONFIGS = ("--oem 1 --psm 6", "--oem 1 --psm 4", "--oem 1 --psm 3", "--oem 1 --psm 11")
GOOD_QUALITY = 0.8               # au-delà, inutile d'essayer les autres modes
_WORDS = ("total", "actif", "passif", "capitaux", "propres", "résultat", "resultat", "bilan", "net", "immobilis",
          "exercice", "dettes", "trésorerie", "tresorerie", "produits", "charges", "capital", "réserves")
MIN_CHARS_PER_PAGE = 10          # en dessous : la page est considérée comme une image sans texte
_state: dict = {}


def ocr_available() -> bool:
    """True si pymupdf, pytesseract et le programme Tesseract (avec 'fra') sont utilisables. Résultat mémorisé."""
    if "ok" in _state:
        return _state["ok"]
    try:
        import pymupdf  # noqa: F401
        import pytesseract

        if settings.tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd
        langs = pytesseract.get_languages(config="")
        _state["ok"] = "fra" in langs
        if not _state["ok"]:
            log.warning("OCR indisponible : langue 'fra' absente de Tesseract (installées : %s)", ", ".join(langs))
    except Exception as err:  # noqa: BLE001 - bibliothèque ou programme manquant
        log.warning("OCR indisponible : %s", err)
        _state["ok"] = False
    return _state["ok"]


def is_scanned(text: str, n_pages: int) -> bool:
    """Un PDF dont le texte natif est quasi vide (< MIN_CHARS_PER_PAGE par page) est un scan."""
    return len(re.sub(r"\s+", "", text)) < MIN_CHARS_PER_PAGE * max(n_pages, 1)


def text_quality(text: str) -> float:
    """Score 0..1 d'un texte OCR : part de caractères lisibles (lettres, chiffres, ponctuation usuelle), part de
    « vrais » mots (au moins 3 lettres, voyelle) et présence de mots comptables. Un texte brouillé score bas."""
    t = text.strip()
    if len(t) < MIN_CHARS_PER_PAGE:
        return 0.0
    compact = re.sub(r"\s+", "", t)
    ok = sum(c.isalnum() or c in ".,;:%()-/'’¦|" for c in compact) / len(compact)
    words = re.findall(r"[A-Za-zÀ-ÿ]{3,}", t)
    real = sum(bool(re.search(r"[aeiouyàâéèêëîïôùûAEIOUY]", w)) for w in words) / len(words) if words else 0.0
    low = t.lower()
    hits = sum(w in low for w in _WORDS)
    return round(0.5 * ok + 0.35 * real + 0.15 * min(hits / 4, 1.0), 3)


def _prepare(img):
    """Niveaux de gris + contraste automatique : aide Tesseract sur les scans pâles ou grisés."""
    from PIL import ImageOps

    return ImageOps.autocontrast(ImageOps.grayscale(img), cutoff=2)


def ocr_image(img, configs=_CONFIGS) -> str:
    """Meilleure lecture d'une image : essaie les modes dans l'ordre, s'arrête dès que la qualité est bonne."""
    import pytesseract

    img, best, best_q = _prepare(img), "", -1.0
    for cfg in configs:
        txt = pytesseract.image_to_string(img, lang="fra", config=cfg).strip()
        q = text_quality(txt)
        if q > best_q:
            best, best_q = txt, q
        if best_q >= GOOD_QUALITY:
            break
    return best


def ocr_pdf(data: bytes, max_pages: int | None = None, dpi: int | None = None) -> str:
    """Texte OCR des premières pages d'un PDF (max_pages) ; chaîne vide en cas d'échec."""
    if not ocr_available():
        return ""
    import pymupdf
    from PIL import Image

    max_pages, dpi = max_pages or settings.ocr_max_pages, dpi or settings.ocr_dpi
    texts = []
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass and not doc.authenticate(""):
                log.warning("PDF protégé par mot de passe : OCR impossible")
                return ""
            for page in list(doc)[:max_pages]:
                img = Image.open(io.BytesIO(page.get_pixmap(dpi=dpi).tobytes("png")))
                texts.append(ocr_image(img))
    except Exception as err:  # noqa: BLE001 - un scan illisible ne doit pas arrêter la collecte
        log.warning("OCR en échec : %s", err)
    return re.sub(r"[ \t]+", " ", "\n".join(texts)).strip()[: settings.document_max_chars]


def ocr_image_table(img, psm: int = 6, gap_ratio: float = 1.2) -> str:
    """Lecture OCR qui garde les colonnes : les mots d'une ligne sont regroupés d'après leurs positions, et une séparation « ¦ »
    est insérée là où l'espace entre deux mots dépasse `gap_ratio` fois la hauteur de la ligne (l'espacement des milliers, plus
    étroit, ne coupe pas un nombre). Même convention de sortie que le texte natif des tableaux (cf. financial_statements.SEP)."""
    import pytesseract
    from pytesseract import Output

    img = _prepare(img)
    d = pytesseract.image_to_data(img, lang="fra", config=f"--oem 1 --psm {psm}", output_type=Output.DICT)
    lines: dict[tuple, list] = {}
    for i, w in enumerate(d["text"]):
        w = (w or "").strip()
        if not w or float(d["conf"][i]) < 0:
            continue
        lines.setdefault((d["block_num"][i], d["par_num"][i], d["line_num"][i]), []).append((d["left"][i], d["width"][i], d["height"][i], w))
    out = []
    # tri vertical : position haute de la ligne
    tops = {k: min(d["top"][i] for i in range(len(d["text"])) if (d["block_num"][i], d["par_num"][i], d["line_num"][i]) == k and (d["text"][i] or "").strip())
            for k in lines}
    for k in sorted(lines, key=lambda k: tops[k]):
        ws = sorted(lines[k])
        h = sorted(x[2] for x in ws)[len(ws) // 2] or 1
        parts, prev_end = [ws[0][3]], ws[0][0] + ws[0][1]
        for left, width, _h, word in ws[1:]:
            parts.append((" ¦ " if left - prev_end > gap_ratio * h else " ") + word)
            prev_end = left + width
        out.append("".join(parts))
    return "\n".join(out)


def ocr_pdf_table(data: bytes, max_pages: int | None = None, dpi: int = 400, psm: int = 6) -> str:
    """Comme ocr_pdf, mais avec la structure en colonnes (ocr_image_table) et une résolution plus élevée."""
    if not ocr_available():
        return ""
    import pymupdf
    from PIL import Image

    max_pages = max_pages or settings.ocr_max_pages
    texts = []
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass and not doc.authenticate(""):
                return ""
            for page in list(doc)[:max_pages]:
                img = Image.open(io.BytesIO(page.get_pixmap(dpi=dpi).tobytes("png")))
                texts.append(ocr_image_table(img, psm=psm))
    except Exception as err:  # noqa: BLE001
        log.warning("OCR (tableau) en échec : %s", err)
    return re.sub(r"[ \t]+", " ", "\n".join(texts)).strip()[: settings.document_max_chars]
