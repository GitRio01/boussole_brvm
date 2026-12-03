"""Explique pourquoi des états financiers ne sont pas exploités (aucune écriture en base).

    python -m scripts.diagnose_statements                   # répartition des échecs + 8 exemples de « total actif ou capitaux propres introuvable »
    python -m scripts.diagnose_statements --reason "exercice introuvable" --samples 5
    python -m scripts.diagnose_statements --since 2018 --linked   # seulement les sociétés cotées, exercices récents
    python -m scripts.diagnose_statements --ticker SNTS.SN

Pour chaque exemple : titre, longueur du texte, présence des mots clés, et les lignes qui contiennent « actif » ou « capitaux ».
Coller la sortie complète pour qu'on adapte le lecteur.
"""
import argparse
import re
from collections import Counter

from sqlalchemy import select

from app.collectors.financial_statements import code_from_title, parse_statement
from app.config import setup_logging
from app.database import SessionLocal, check_connection
from app.models import Document
from app.pipeline.balance_sheets import CHUNK, _retry

KIND = [("rapport d'activité / communiqué", r"rapport d.activit|communiqu|chiffre d.affaires|activit[ée]s?\b"),
        ("rapport de commissaires aux comptes", r"commissaires? aux comptes|rapport g[ée]n[ée]ral|rapport sp[ée]cial"),
        ("états financiers annuels", r"[ée]tats? financiers?|comptes? (?:annuels|sociaux|consolid)|bilan"),
        ("autre", r".")]


def kind(title: str) -> str:
    t = title.lower()
    return next(k for k, rx in KIND if re.search(rx, t))


def main() -> int:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--reason", default="total actif ou capitaux propres introuvable")
    p.add_argument("--samples", type=int, default=8)
    p.add_argument("--ticker")
    p.add_argument("--since", type=int, default=0, help="n'examiner que les exercices >= cette année (d'après le titre), ex. 2018")
    p.add_argument("--unreliable", action="store_true", help="lister les lectures écartées pour « total passif ≠ total actif » avec les lignes concernées")
    p.add_argument("--dump", type=int, default=0, metavar="N", help="afficher les N premiers caractères du texte des documents examinés (avec --ticker et --since)")
    p.add_argument("--bucket", choices=("both", "actif", "cp", "none"),
                   help="n'afficher que les exemples : both = total actif ET capitaux propres présents dans le texte (le groupe où la lecture échoue "
                        "alors que les libellés existent) ; actif = total actif seul ; cp = capitaux propres seuls ; none = ni l'un ni l'autre")
    p.add_argument("--linked", action="store_true", help="n'examiner que les sociétés cotées reconnues")
    a = p.parse_args()
    if not check_connection():
        print("Connexion impossible à la base : vérifier DATABASE_URL.")
        return 2
    with SessionLocal() as db:
        ids = _retry(db, lambda: list(db.scalars(select(Document.id).where(Document.doc_type == "etats_financiers",
                                                                             Document.text.is_not(None), Document.needs_ocr.is_(False)))))
        db.commit()
        reasons, kinds, empty, samples, flags = Counter(), Counter(), 0, [], Counter()
        for k in range(0, len(ids), CHUNK):
            chunk = ids[k:k + CHUNK]
            rows = _retry(db, lambda: db.execute(select(Document.id, Document.title, Document.ticker, Document.text, Document.url)
                                                 .where(Document.id.in_(chunk))).all())
            db.commit()
            for _id, title, ticker, text, url in rows:
                if a.ticker and (ticker or "").upper() != a.ticker.upper():
                    continue
                ym = re.findall(r"20\d{2}", title or "")
                if a.since and (not ym or int(ym[-1]) < a.since):
                    continue
                if a.linked and not (ticker or code_from_title(title or "")):
                    continue
                res, why = parse_statement(title or "", text or "")
                if a.unreliable:
                    if res and any(w.startswith(("total passif", "total_assets: colonnes", "equity: colonnes")) for w in res["warnings"]):
                        samples.append((title, ticker, url, text or "", res))
                    continue
                reasons[why if res is None else "exploité"] += 1
                if res is None and why == a.reason:
                    kinds[kind(title or "")] += 1
                    if len(text or "") < 300:
                        empty += 1
                    samples.append((title, ticker, url, text or ""))
                    if a.dump:
                        print("\n" + "#" * 100 + f"\n{ticker} | {title}\n{url}\n" + (text or "")[:a.dump])
                    low = (text or "").lower()
                    flags[("total actif/général présent" if re.search(r"total\s+(?:g[ée]n[ée]ral\s+)?(?:de l.)?actif", low) else "total actif absent",
                           "capitaux propres présents" if re.search(r"capitaux propres|fonds propres|situation nette", low) else "capitaux propres absents",
                           "texte court (<1500)" if len(text or "") < 1500 else "texte normal")] += 1
    if a.unreliable:
        print(f"{len(samples)} lectures écartées pour incohérence actif/passif. Exemples :")
        for title, ticker, url, text, res in samples[::max(1, len(samples) // max(1, a.samples))][:a.samples]:
            print("\n" + "=" * 100 + f"\n{ticker} | {title}\n{url}\nlu : {res['evidence'].get('total_assets')}  | avertissements : {res['warnings']}")
            for ln in [l.strip()[:150] for l in text.splitlines() if re.search(r"total\s+(?:g[ée]n[ée]ral\s+)?(?:de l.|du |de )?(?:actif|passif)", l, re.I)][:6]:
                print("   >", ln)
        return 0
    print("Résultat de la lecture :", ", ".join(f"{k} ({v})" for k, v in reasons.most_common()))
    print(f"\n« {a.reason} » : {len(samples)} documents ; texte presque vide (<300 car.) : {empty}")
    print("Nature d'après le titre :", ", ".join(f"{k} ({v})" for k, v in kinds.most_common()))
    print("Répartition (total actif / capitaux propres / taille du texte) :")
    for k, v in flags.most_common():
        print(f"   {v:4d}  " + " ; ".join(k))
    def _bucket(text):
        low = text.lower()
        ta = bool(re.search(r"total\s+(?:g[ée]n[ée]ral\s+)?(?:de l.)?actif", low))
        cp = bool(re.search(r"capitaux propres|fonds propres|situation nette", low))
        return "both" if ta and cp else "actif" if ta else "cp" if cp else "none"
    if a.bucket:
        samples = [x for x in samples if len(x[3]) >= 1500 and _bucket(x[3]) == a.bucket]
        print(f"\nGroupe « {a.bucket} » : {len(samples)} documents")
    step = max(1, len(samples) // max(1, a.samples))
    for title, ticker, url, text in samples[::step][:a.samples]:
        low = text.lower()
        print("\n" + "=" * 100)
        print(f"{ticker} | {title}\n{url}\n{len(text)} caractères ; 'total actif' : {'total actif' in low or 'total de l' in low} ; "
              f"'capitaux propres' : {'capitaux propres' in low} ; 'bilan' : {'bilan' in low}; ';' séparateur : {text.count('¦')}")
        tl = text.splitlines()
        key = [i for i, ln in enumerate(tl) if re.search(r"total\s+(?:g[ée]n[ée]ral\s+)?(?:de l.)?actif|capitaux propres|fonds propres|total g[ée]n[ée]ral", ln, re.I)][:8]
        hits = [ln.strip()[:140] for ln in tl if re.search(r"total|capitaux|fonds propres", ln, re.I)][:14]
        for ln in hits:
            print("   >", ln)
        if a.bucket:
            print("   -- lignes clés avec la ligne suivante --")
            for i in key:
                print("   #", tl[i].strip()[:140])
                if i + 1 < len(tl):
                    print("   +", tl[i + 1].strip()[:140])
        if not hits:
            print("   (aucune ligne avec actif/capitaux) début du texte :")
            print("   " + text[:300].replace("\n", "\n   "))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
