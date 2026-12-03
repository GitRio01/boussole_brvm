"""Inventorie puis télécharge les rapports des sociétés cotées publiés sur brvm.org.

    python -m scripts.crawl_brvm_reports --inventaire                 # liste les sociétés, parcourt leurs pages -> manifeste JSON
    python -m scripts.crawl_brvm_reports --inventaire --max-societes 3  # essai sur 3 sociétés
    python -m scripts.crawl_brvm_reports --reclasser                                      # après modification des règles de classement
    python -m scripts.crawl_brvm_reports --telecharger --types etats rapport_annuel
    python -m scripts.crawl_brvm_reports --telecharger --limite 50 --dry-run

Source : https://www.brvm.org/fr/rapports-societes-cotees (liste) puis /fr/rapports-societe-cotes/<slug>?page=N.
Le manifeste (data/raw/rapports_societes.json) est reprenable : une société déjà inventoriée est ignorée
(--refaire pour tout reprendre). Les PDF vont dans data/raw/rapports/<slug>/<fichier>.pdf ; un fichier déjà
présent n'est jamais retéléchargé. Aucune écriture en base : l'analyse des PDF téléchargés est une étape à part.
"""
from __future__ import annotations

import argparse
import json
import logging
import re
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from app.collectors.brvm_docs import BRVM, parse_listing
from app.collectors.http import Fetcher
from app.config import setup_logging

log = logging.getLogger("crawl_brvm_reports")

LISTE = f"{BRVM}/fr/rapports-societes-cotees"
PAGE_SOCIETE = f"{BRVM}/fr/rapports-societe-cotes/"
MAX_PAGES = 40   # garde-fou : aucune société n'a autant de pages

# Classement par mots du titre (ordre = priorité).
TYPES = (
    ("commissaires", r"attestation|commissaires?\s+aux\s+comptes"),
    ("etats", r"[ée]tats?\s+financiers?|comptes\s+(annuels|consolid|sociaux)|\bbilan|financial\s+stat"),
    ("semestriel", r"semestr"),
    ("trimestriel", r"trimestr"),
    ("rapport_annuel", r"rapports?\s+(financier\s+)?annuels?|rapport\s+de\s+gestion"),
    ("ag", r"assembl[ée]e|conseil\s+d.administration|convocation|r[ée]solutions?"),
    ("dividende", r"dividende|paiement"),
    ("activite", r"rapports?\s+d.activit[ée]|activit[ée]s?\s+(annuelles?|du)|chiffre\s+d.affaires"),
    ("communique", r"communiqu[ée]|r[ée]sultats?\s+financiers?|commentaires?"),
)


def classer(titre: str) -> str:
    for nom, rx in TYPES:
        if re.search(rx, titre, re.I):
            return nom
    return "autre"


def slugs_societes(html: str) -> list[str]:
    """Slugs des sociétés présentes sur la page de liste (liens /fr/rapports-societe-cotes/<slug>)."""
    soup, vus = BeautifulSoup(html, "html.parser"), []
    for a in soup.find_all("a", href=True):
        m = re.search(r"/fr/rapports-societe-cotes/([^/?#]+)", urljoin(BRVM, a["href"]))
        if m and m.group(1) not in vus:
            vus.append(m.group(1))
    return vus


def toutes_les_societes(fetcher) -> list[str]:
    """Parcourt la page de liste (?page=N) jusqu'à ce qu'aucune nouvelle société n'apparaisse."""
    slugs: list[str] = []
    for page in range(MAX_PAGES):
        url = LISTE + (f"?page={page}" if page else "")
        nouveaux = [s for s in slugs_societes(fetcher.get(url).text) if s not in slugs]
        if not nouveaux:
            break
        slugs += nouveaux
    return slugs


def inventorier_societe(fetcher, slug: str) -> list[dict]:
    docs, vus = [], set()
    for page in range(MAX_PAGES):
        url = PAGE_SOCIETE + slug + (f"?page={page}" if page else "")
        items = parse_listing(fetcher.get(url).text, url)
        nouveaux = [i for i in items if i["url"] not in vus]
        if not nouveaux:
            break
        for i in nouveaux:
            vus.add(i["url"])
            docs.append({"slug": slug, "url": i["url"], "titre": i["title"], "type": classer(i["title"]),
                         "date": i["published_at"].date().isoformat() if i["published_at"] else None})
    return docs


def charger(chemin: Path) -> dict:
    return json.loads(chemin.read_text(encoding="utf-8")) if chemin.exists() else {"societes": {}}


def inventaire(a) -> int:
    chemin = Path(a.manifeste)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    man, f = charger(chemin), Fetcher()
    slugs = toutes_les_societes(f)
    print(f"{len(slugs)} sociétés sur la page de liste")
    if a.max_societes:
        slugs = slugs[:a.max_societes]
    for k, slug in enumerate(slugs, 1):
        if slug in man["societes"] and not a.refaire:
            continue
        try:
            docs = inventorier_societe(f, slug)
        except Exception as err:  # noqa: BLE001 - on continue avec les autres sociétés
            print(f"  [{k}/{len(slugs)}] {slug} : ÉCHEC {err}")
            continue
        man["societes"][slug] = docs
        chemin.write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")   # reprenable
        print(f"  [{k}/{len(slugs)}] {slug} : {len(docs)} documents")
    resume(man)
    print(f"Manifeste : {chemin.resolve()}")
    return 0


def resume(man: dict) -> None:
    tous = [d for docs in man["societes"].values() for d in docs]
    par_type: dict[str, int] = {}
    for d in tous:
        par_type[d["type"]] = par_type.get(d["type"], 0) + 1
    for t in par_type:
        ex = [d["titre"][:90] for d in tous if d["type"] == t][::max(1, par_type[t] // 3)][:3]
        print(f"  exemples {t}: " + " | ".join(ex))
    print(f"Total : {len(tous)} documents, {sum(1 for v in man['societes'].values() if v)} sociétés avec documents")
    print("Par type :", ", ".join(f"{k}={v}" for k, v in sorted(par_type.items(), key=lambda x: -x[1])))


def reclasser(a) -> int:
    chemin = Path(a.manifeste)
    man = charger(chemin)
    for docs in man["societes"].values():
        for d in docs:
            d["type"] = classer(d["titre"])
    chemin.write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
    resume(man)
    return 0


def telecharger(a) -> int:
    man = charger(Path(a.manifeste))
    if not man["societes"]:
        raise SystemExit("Manifeste vide : lance d'abord --inventaire.")
    sel = [d for docs in man["societes"].values() for d in docs if d["type"] in a.types]
    if a.societe:
        sel = [d for d in sel if d["slug"] in a.societe]
    sel.sort(key=lambda d: d["date"] or "", reverse=True)   # les plus récents d'abord
    if a.limite:
        sel = sel[:a.limite]
    print(f"{len(sel)} PDF sélectionnés (types : {', '.join(a.types)})")
    if a.dry_run:
        for d in sel[:15]:
            print(f"  {d['slug']:<28} {d['date'] or '?':<11} {d['type']:<15} {d['titre'][:70]}")
        print("--dry-run : rien téléchargé.")
        return 0
    f, ok, deja, echec = Fetcher(), 0, 0, 0
    for d in sel:
        dest = Path(a.sortie) / d["slug"] / d["url"].rsplit("/", 1)[-1].split("?")[0]
        if dest.exists() and dest.stat().st_size > 1000:
            deja += 1
            continue
        try:
            contenu = f.get(d["url"]).content
        except Exception as err:  # noqa: BLE001
            echec += 1
            print(f"  ÉCHEC {dest.name} : {err}")
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(contenu)
        ok += 1
        if ok % 25 == 0:
            print(f"  {ok} téléchargés…")
    print(f"Terminé : {ok} nouveaux, {deja} déjà présents, {echec} en échec -> {Path(a.sortie).resolve()}")
    return 1 if echec else 0


def main() -> int:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--inventaire", action="store_true")
    p.add_argument("--telecharger", action="store_true")
    p.add_argument("--reclasser", action="store_true", help="recalcule le type de chaque document du manifeste (sans réseau)")
    p.add_argument("--manifeste", default="../data/raw/rapports_societes.json")
    p.add_argument("--sortie", default="../data/raw/rapports")
    p.add_argument("--max-societes", type=int, default=0)
    p.add_argument("--refaire", action="store_true")
    p.add_argument("--types", nargs="+", default=["etats", "rapport_annuel"], choices=[t[0] for t in TYPES] + ["autre"])
    p.add_argument("--societe", nargs="+", help="slugs à limiter (ex. bbgci air-liquide-ci)")
    p.add_argument("--limite", type=int, default=0)
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    if a.inventaire + a.telecharger + a.reclasser != 1:
        p.error("choisis exactement une action : --inventaire, --reclasser ou --telecharger")
    return inventaire(a) if a.inventaire else reclasser(a) if a.reclasser else telecharger(a)


if __name__ == "__main__":
    raise SystemExit(main())
