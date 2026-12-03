"""Récupère les logos et les fiches des acteurs du marché depuis les annuaires officiels de brvm.org.

    python -m scripts.collect_logos                # annuaires -> logos téléchargés + index.json + rapprochement
    python -m scripts.collect_logos --dry-run      # n'écrit ni image ni fichier
    python -m scripts.collect_logos --seuil 0.7    # exigence du rapprochement nom -> ticker / SGI

Sortie (servie telle quelle par le frontend) : frontend/public/logos/<catégorie>/<nom>.<ext> et
frontend/public/logos/index.json = { entites: [...], tickers: {TICKER: id}, sgi: {id_sgi: id} }.
Un logo absent du site reste absent (l'interface affiche alors les initiales). Pour corriger un rapprochement,
créer data/logos_surcharges.json : {"SNTS": "societes-cotees/sonatel-senegal", ...}. Relançable ; images déjà là = ignorées.
"""
from __future__ import annotations

import argparse
import json
import logging
from datetime import date
from pathlib import Path

from app.collectors.http import Fetcher
from app.nlp.names import full_name
from app.collectors.logos import BRVM, trouver_entite, CATEGORIES, extension, meilleur, parse_annuaire, slug
from app.config import setup_logging

log = logging.getLogger("collect_logos")
MAX_PAGES = 30
SGI_JSON = Path(__file__).resolve().parent.parent / "app" / "data" / "sgi.json"


def lire_annuaire(f, chemins) -> list[dict]:
    """Lit un ou plusieurs annuaires paginés (?page=N) jusqu'à ce qu'une page n'apporte plus de nouveau nom."""
    vus, out = set(), []
    for chemin in ([chemins] if isinstance(chemins, str) else chemins):
        for page in range(MAX_PAGES):
            url = f"{BRVM}{chemin}" + (f"?page={page}" if page else "")
            try:
                lignes = parse_annuaire(f.get(url).text, url)
            except Exception as err:  # noqa: BLE001 - un annuaire en échec n'arrête pas les autres
                print(f"    {chemin} page {page + 1} : ÉCHEC {err}")
                break
            nouvelles = [x for x in lignes if x["nom"] not in vus]
            if not nouvelles:
                break
            vus.update(x["nom"] for x in nouvelles)
            out += nouvelles
    return out


def instruments() -> list[dict]:
    """Titres du projet (ticker, nom, pays) ; liste vide si la base n'est pas joignable."""
    try:
        from sqlalchemy import select

        from app.database import SessionLocal
        from app.models import Instrument

        with SessionLocal() as db:
            return [{"ticker": i.ticker, "nom": full_name(i.code or i.ticker.split(".")[0], i.name) or i.ticker, "pays_code": i.country}
                    for i in db.scalars(select(Instrument).where(Instrument.instrument_type == "action"))]
    except Exception as err:  # noqa: BLE001
        print(f"  (base indisponible, rapprochement des titres ignoré : {err.__class__.__name__})")
        return []


def main() -> int:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--sortie", default="frontend/public/logos")
    p.add_argument("--seuil", type=float, default=0.72)
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    f, sortie = Fetcher(), Path(a.sortie)
    entites, nb_img, nb_deja, nb_echec = [], 0, 0, 0
    for cle, libelle, chemin in CATEGORIES:
        lignes = lire_annuaire(f, chemin)
        sans_logo = sum(1 for x in lignes if not x["logo_url"])
        print(f"{libelle:<40} {len(lignes):>3} acteurs, {len(lignes) - sans_logo} logos")
        pris: set[str] = set()
        for x in lignes:
            nom_fichier = slug(x["nom"])
            while nom_fichier in pris:
                nom_fichier += "-2"
            pris.add(nom_fichier)
            ident, logo = f"{cle}/{nom_fichier}", None
            if x["logo_url"]:
                dest = sortie / cle / f"{nom_fichier}.{extension(x['logo_url'])}"
                logo = f"/logos/{cle}/{dest.name}"
                if dest.exists() and dest.stat().st_size > 200:
                    nb_deja += 1
                elif not a.dry_run:
                    try:
                        r = f.get(x["logo_url"])
                        if not r.headers.get("content-type", "").startswith("image/") or len(r.content) < 200:
                            raise ValueError("réponse qui n'est pas une image")
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.write_bytes(r.content)
                        nb_img += 1
                    except Exception as err:  # noqa: BLE001
                        nb_echec += 1
                        logo = None
                        print(f"    logo de {x['nom']} : ÉCHEC {err}")
            entites.append({"id": ident, "categorie": cle, **{k: x[k] for k in ("nom", "pays_code", "pays", "adresse", "telephone", "site", "page")}, "logo": logo})

    # Rapprochement avec les titres (société cotée ou émetteur d'obligations) et avec l'annuaire SGI du projet.
    surcharges = Path("data/logos_surcharges.json")
    manuels = json.loads(surcharges.read_text(encoding="utf-8")) if surcharges.exists() else {}
    cot = [e for e in entites if e["categorie"] == "societes-cotees"]
    tickers: dict[str, str] = {}
    for tk, designation in manuels.items():          # {ticker: identifiant OU morceau du nom de l'annuaire}
        e = trouver_entite(designation, cot)
        if e:
            tickers[tk] = e["id"]
        else:
            print(f"  surcharge ignorée : {tk} -> « {designation} » (absent ou ambigu dans l'annuaire)")
    incertains, introuvables = [], []
    for i in instruments():
        if i["ticker"] in tickers:
            continue
        e, s = meilleur(i["nom"], cot, i["pays_code"])
        if e and s >= a.seuil:
            tickers[i["ticker"]] = e["id"]
        elif e and s >= 0.5:
            incertains.append(f"{i['ticker']} ({i['nom']}) ~ {e['nom']} [{s:.2f}]")
        else:
            introuvables.append(f"{i['ticker']} ({i['nom']})")
    sgi_ids: dict[str, str] = {}
    sgi_ent = [e for e in entites if e["categorie"] == "sgi"]
    non_sgi = []
    for s_ in json.loads(SGI_JSON.read_text(encoding="utf-8"))["sgis"]:
        e, s = meilleur(s_["name"], sgi_ent, s_.get("country"))
        if e and s >= a.seuil:
            sgi_ids[str(s_["id"])] = e["id"]
        else:
            non_sgi.append(s_["name"])
    print(f"\nTitres reliés à un logo : {len(tickers)} | SGI reliées : {len(sgi_ids)}/{len(sgi_ids) + len(non_sgi)}")
    for titre, liste in (("Titres à vérifier (rapprochement incertain)", incertains), ("Titres sans correspondance dans l'annuaire", introuvables), ("SGI sans correspondance", non_sgi)):
        if liste:
            print(f"{titre} ({len(liste)}) :\n  " + "\n  ".join(liste))
    print(f"Logos : {nb_img} téléchargés, {nb_deja} déjà présents, {nb_echec} en échec")
    if a.dry_run:
        print("--dry-run : rien écrit.")
        return 0
    sortie.mkdir(parents=True, exist_ok=True)
    (sortie / "index.json").write_text(json.dumps({"genere": date.today().isoformat(), "entites": entites, "tickers": tickers, "sgi": sgi_ids},
                                                   ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Index : {(sortie / 'index.json').resolve()}")
    return 1 if nb_echec else 0


if __name__ == "__main__":
    raise SystemExit(main())
