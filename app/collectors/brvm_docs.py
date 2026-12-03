"""Documents officiels PDF de la BRVM (bulletins, avis, annonces des émetteurs...) et des sociétés (Sika).

Étapes : page de liste -> liens PDF nouveaux (absents de la base) -> téléchargement poli -> extraction du
texte (pypdf) -> table `documents`. Un PDF sans texte (scan) est enregistré avec needs_ocr = True : l'OCR
(déjà expérimenté dans Scraper_brvm_v3_OCR.ipynb) pourra être branché plus tard.
"""
from __future__ import annotations

import hashlib
import io
import logging
import re
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Document

log = logging.getLogger(__name__)
logging.getLogger("pypdf").setLevel(logging.ERROR)   # avertissements sans gravité sur des PDF mal formés
BRVM = "https://www.brvm.org"

# type de document -> (page de liste, paginée par ?page=N à partir de 0)
SOURCES: dict[str, str] = {
    "boc": f"{BRVM}/fr/bulletins-officiels-de-la-cote",
    "avis": f"{BRVM}/fr/marche/avis-et-publications/avis",
    "bulletin_mensuel": f"{BRVM}/fr/bulletins-mensuels",
    "stats_trimestrielles": f"{BRVM}/fr/statistiques-trimestrielles",
    "annee_boursiere": f"{BRVM}/fr/annees-boursieres",
    "donnees_economiques": f"{BRVM}/fr/publications/donnees-economiques",
    "convocations_ag": f"{BRVM}/fr/emetteurs/type-annonces/convocations-assemblees-generales",
    "projets_resolution": f"{BRVM}/fr/emetteurs/type-annonces/projets-de-resolution",
    "notations": f"{BRVM}/fr/emetteurs/type-annonces/notations-financieres",
    "communiques_emetteurs": f"{BRVM}/fr/emetteurs/type-annonces/communiques",
    "changements_dirigeants": f"{BRVM}/fr/emetteurs/type-annonces/changements-de-dirigeants",
    "franchissements_seuil": f"{BRVM}/fr/emetteurs/type-annonces/franchissements-de-seuil",
    "rapports_societes": f"{BRVM}/fr/rapports-societes-cotees",
}
# États financiers : la liste ne pointe pas vers les PDF mais vers une page d'article par société (« Lire la suite »),
# qui contient le PDF. Liste paginée par ?page=N (0 = la plus récente).
FINANCIAL_LISTING = f"{BRVM}/fr/type-document/etats-financiers"
BCEAO = "https://www.bceao.int"
# Listes BCEAO (Drupal : ?page=N, N à partir de 0). PDF : taux mensuels, résultats d'adjudications, rapports.
BCEAO_SOURCES: dict[str, str] = {
    "bceao_taux_directeurs": f"{BCEAO}/fr/documents/taux-directeurs-de-la-bceao",
    "bceao_marche_monetaire": f"{BCEAO}/fr/appels-offres/marche-mon%C3%A9taire",
    "bceao_interbancaire": f"{BCEAO}/fr/documents/evolution-du-marche-interbancaire-de-luemoa",
    "bceao_operations_interbancaires": f"{BCEAO}/fr/documents/operations-effectuees-sur-le-marche-interbancaire-de-lumoa-0",
    "bceao_titres_publics": f"{BCEAO}/fr/documents/marche-des-titres-publics-et-prives-emis-par-appel-public",
    "bceao_taux_interet_legal": f"{BCEAO}/fr/documents/taux-dinteret-legal",
}
_DATE_IN_NAME = re.compile(r"(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)")
_DATE_IN_TEXT = re.compile(r"(\d{2})/(\d{2})/(\d{4})")
_MONTHS = {"janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
           "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "décembre": 12, "decembre": 12}
_DATE_FR = re.compile(r"(\d{1,2})\s+(" + "|".join(_MONTHS) + r")\s+(20\d{2}|19\d{2})", re.I)


def _guess_date(name: str, text: str) -> datetime | None:
    m = _DATE_FR.search(text)
    if m:
        try:
            return datetime(int(m.group(3)), _MONTHS[m.group(2).lower()], int(m.group(1)))
        except ValueError:
            pass
    for rx, order in ((_DATE_IN_NAME, (1, 2, 3)), (_DATE_IN_TEXT, (3, 2, 1))):
        src = name if rx is _DATE_IN_NAME else text
        m = rx.search(src)
        if m:
            try:
                return datetime(int(m.group(order[0])), int(m.group(order[1])), int(m.group(order[2])))
            except ValueError:
                pass
    return None


def parse_listing(html: str, base_url: str) -> list[dict]:
    """Page de liste -> [{url, title, published_at}] pour chaque lien PDF (le titre vient de la ligne du tableau)."""
    soup, seen, out = BeautifulSoup(html, "html.parser"), set(), []
    for a in soup.find_all("a", href=True):
        href = a["href"].split("#")[0]
        if not re.search(r"\.pdf(\?|$)", href, re.I):
            continue
        url = urljoin(base_url, href)
        if url in seen:
            continue
        seen.add(url)
        row = a.find_parent(["tr", "li", "article", "div"])
        text = " ".join((row.get_text(" ", strip=True) if row else a.get_text(" ", strip=True)).split())
        ttr = a.select_one(".ttr")
        title = (" ".join(ttr.get_text(" ", strip=True).split()) if ttr
                 else re.sub(r"\s*Télécharger\s*$", "", text).strip()) or url.rsplit("/", 1)[-1]
        out.append({"url": url, "title": title[:500], "published_at": _guess_date(url.rsplit("/", 1)[-1], text)})
    return out


def parse_article_listing(html: str, base_url: str) -> list[dict]:
    """Liste d'articles -> [{url, title}] : chaque entrée est un titre h2 qui est un lien vers la page de l'article."""
    soup, seen, out = BeautifulSoup(html, "html.parser"), set(), []
    for a in soup.select("h2 a[href]"):
        url = urljoin(base_url, a["href"].split("#")[0])
        title = " ".join(a.get_text(" ", strip=True).split())
        if url in seen or not title or "/type-document/" in url:
            continue
        seen.add(url)
        out.append({"url": url, "title": title[:500]})
    return out


def collect_financial_statements(db: Session, fetcher, pages: int = 1, max_new: int | None = None,
                                 errors: list[str] | None = None) -> int:
    """États financiers des sociétés cotées : liste -> page d'article -> PDF(s) -> texte. Un titre déjà en base n'est pas
    rechargé. Retourne le nombre de PDF ajoutés. Le texte brut est conservé ; l'extraction des chiffres se fait à part
    (app/collectors/financial_statements.py), ce qui permet de la refaire sans retélécharger."""
    added = 0
    for page in range(pages):
        url = FINANCIAL_LISTING if page == 0 else f"{FINANCIAL_LISTING}?page={page}"
        try:
            entries = parse_article_listing(fetcher.get(url).text, url)
        except Exception as err:  # noqa: BLE001
            if errors is None:
                raise
            log.warning("Page de liste inaccessible %s : %s", url, str(err)[:150])
            errors.append(f"etats_financiers page {page} ({type(err).__name__})")
            break
        if not entries:
            break
        known = set(db.scalars(select(Document.title).where(Document.doc_type == "etats_financiers",
                                                            Document.title.in_([e["title"] for e in entries]))))
        db.commit()
        for e in (e for e in entries if e["title"] not in known):
            if max_new is not None and added >= max_new:
                return added
            try:
                pdfs = parse_listing(fetcher.get(e["url"]).text, e["url"])
            except Exception as err:  # noqa: BLE001
                log.warning("Article inaccessible %s : %s", e["url"], str(err)[:150])
                continue
            for item in pdfs:
                if db.scalar(select(Document.id).where(Document.url == item["url"])):
                    continue
                try:
                    resp = fetcher.get(item["url"])
                    if len(resp.content) > settings.document_max_mb * 1_000_000:
                        continue
                    text, needs_ocr = statement_text(resp.content)
                    chash = hashlib.sha256(resp.content).hexdigest()
                except Exception as err:  # noqa: BLE001
                    log.warning("Téléchargement impossible %s : %s", item["url"], err)
                    continue
                db.add(Document(source="brvm", doc_type="etats_financiers", url=item["url"], title=clean_text(e["title"]),
                                published_at=_guess_date(item["url"].rsplit("/", 1)[-1], ""), text=clean_text(text),
                                needs_ocr=needs_ocr, content_hash=chash))
                try:
                    _commit(db)
                    added += 1
                except RuntimeError as err:
                    log.warning("%s", err)
                except Exception as err:  # noqa: BLE001 - un document défectueux ne doit pas arrêter toute la collecte
                    db.rollback()
                    log.warning("Document ignoré %s : %s", item["url"], str(err)[:150])
    return added


def clean_text(text: str | None) -> str:
    """PostgreSQL refuse les octets NUL (0x00), fréquents dans certains PDF : on les retire."""
    return (text or "").replace("\x00", "")


def extract_pdf_text(data: bytes, max_chars: int | None = None) -> str:
    """Texte d'un PDF (pypdf). Chaîne vide si illisible ou scanné."""
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            reader.decrypt("")   # beaucoup de PDF « protégés » s'ouvrent avec un mot de passe vide
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception as err:  # noqa: BLE001 - PDF corrompu : on n'interrompt pas la collecte
        log.warning("PDF illisible : %s", err)
        return ""
    return clean_text(re.sub(r"[ \t]+", " ", text).strip())[: max_chars or settings.document_max_chars]


def _commit(db: Session) -> None:
    """Valide ; si la connexion a été coupée par le serveur, repart sur une connexion neuve (1 nouvel essai)."""
    from sqlalchemy.exc import DBAPIError

    try:
        db.commit()
    except DBAPIError as err:
        if not err.connection_invalidated:
            raise
        db.rollback()
        raise RuntimeError("connexion base coupée, document ignoré (sera repris à la prochaine exécution)") from err


def statement_text(data: bytes) -> tuple[str, bool]:
    """Texte d'un état financier : lecture par coordonnées (colonnes séparées par « ¦ ») quand elle donne du texte,
    sinon texte pypdf / OCR. Les colonnes N et N-1 ne sont ainsi pas collées en un seul nombre."""
    from app.collectors.financial_statements import extract_layout_text

    layout = clean_text(extract_layout_text(data))
    if len(layout) > 500:
        return layout[: settings.document_max_chars * 3], False
    return extract_text_or_ocr(data)


def extract_text_or_ocr(data: bytes) -> tuple[str, bool]:
    """(texte, ocr_manquant). Texte natif d'abord ; si le PDF est un scan, OCR (Tesseract) quand il est installé.
    ocr_manquant = True : PDF scanné qu'on n'a pas pu lire -> à traiter plus tard avec scripts.ocr_pending."""
    from app.collectors import ocr

    text = extract_pdf_text(data)
    try:
        from pypdf import PdfReader
        n_pages = len(PdfReader(io.BytesIO(data)).pages)
    except Exception:  # noqa: BLE001
        n_pages = 1
    if not ocr.is_scanned(text, n_pages):
        return text, False
    ocr_text = ocr.ocr_pdf(data)
    return (ocr_text if len(ocr_text) > len(text) else text), not (ocr_text or text)


def collect_documents(db: Session, fetcher, doc_type: str, listing_url: str, pages: int = 1, source: str = "brvm",
                      download: bool = True, max_new: int | None = None, errors: list[str] | None = None) -> int:
    """Collecte les documents nouveaux d'une liste (page 0 .. pages-1). Retourne le nombre ajouté.

    Une page de liste inaccessible n'annule pas ce qui est déjà collecté : on s'arrête là pour cette rubrique et
    on l'ajoute à `errors` (si fourni) ; sans `errors`, l'exception est propagée comme avant.
    """
    added = 0
    for page in range(pages):
        url = listing_url if page == 0 else f"{listing_url}?page={page}"
        try:
            items = parse_listing(fetcher.get(url).text, url)
        except Exception as err:  # noqa: BLE001
            if errors is None:
                raise
            log.warning("Page de liste inaccessible %s : %s", url, str(err)[:150])
            errors.append(f"{doc_type} page {page} ({type(err).__name__})")
            break
        if not items:
            break
        known = set(db.scalars(select(Document.url).where(Document.url.in_([i["url"] for i in items]))))
        db.commit()   # libère la connexion : Supabase coupe les transactions restées ouvertes pendant les téléchargements
        for it in (i for i in items if i["url"] not in known):
            if max_new is not None and added >= max_new:
                return added
            text, needs_ocr, chash = None, False, None
            if download:
                try:
                    resp = fetcher.get(it["url"])
                    if len(resp.content) > settings.document_max_mb * 1_000_000:
                        log.warning("PDF trop volumineux ignoré : %s", it["url"])
                        continue
                    text, needs_ocr = extract_text_or_ocr(resp.content)
                    chash = hashlib.sha256(resp.content).hexdigest()
                except Exception as err:  # noqa: BLE001 - un PDF en échec ne bloque pas les autres
                    log.warning("Téléchargement impossible %s : %s", it["url"], err)
                    continue
            db.add(Document(source=source, doc_type=doc_type, url=it["url"], title=it["title"],
                            published_at=it["published_at"], text=text, needs_ocr=needs_ocr, content_hash=chash))
            try:
                _commit(db)      # un document par transaction : une interruption ne fait rien perdre
                added += 1
            except RuntimeError as err:
                log.warning("%s", err)
    return added


def store_listed_documents(db: Session, fetcher, items: list[dict], download: bool = True) -> int:
    """Documents déjà listés (ex. communiqués Sika : url, titre, société, date) : télécharge les nouveaux."""
    known = set(db.scalars(select(Document.url).where(Document.url.in_([i["url"] for i in items])))) if items else set()
    added = 0
    for it in items:
        if it["url"] in known:
            continue
        text, needs_ocr, chash = None, False, None
        if download and it["url"].lower().split("?")[0].endswith(".pdf"):
            try:
                resp = fetcher.get(it["url"])
                text, needs_ocr = extract_text_or_ocr(resp.content)
                chash = hashlib.sha256(resp.content).hexdigest()
            except Exception as err:  # noqa: BLE001
                log.warning("Téléchargement impossible %s : %s", it["url"], err)
                continue
        db.add(Document(source=it["source"], doc_type=it["doc_type"], url=it["url"], title=it["title"][:500],
                        company=it.get("company"), published_at=it.get("published_at"), text=text,
                        needs_ocr=needs_ocr, content_hash=chash))
        added += 1
    db.commit()
    return added
