r"""Dernière date et dates absentes de CHAQUE table de collecte depuis une date (lecture seule : n'écrit rien).

    python -m scripts.controle_dates                      # depuis le 2026-10-01
    python -m scripts.controle_dates --depuis 2026-10-01

Pour chaque table : dernière date présente, nombre de jours avec des données depuis `--depuis`, et
  * tables « quotidiennes » (cours, relevés en direct, actualités, documents, obligations) : les séries de jours ouvrés sans aucune ligne
    (seuil propre à chaque table : une actualité peut manquer un jour, pas un cours) ;
  * tables « ponctuelles » (dividendes, états financiers, bilans, macro) : nombre de lignes par mois, les mois vides sont signalés.
Puis, pour chaque étape de la collecte (journal_collecte) : dernière exécution et dernière exécution réussie, avec le message d'erreur.
Un jour absent peut être un jour férié : à confirmer, ce n'est pas toujours une collecte manquée.
"""
import argparse
import sys
from collections import Counter
from datetime import date, timedelta

from sqlalchemy import Date, func, select

from app import models
from app.database import SessionLocal, check_connection

# (libellé, modèle, colonne de date, mode, seuil en jours ouvrés consécutifs sans ligne pour signaler un trou)
TABLES = [
    ("cours de marché (cours_marche)", "MarketPrice", "session_date", "quotidienne", 1),
    ("relevés en direct (cours_intraday)", "IntradayQuote", "quoted_at", "quotidienne", 2),
    ("actualités", "NewsArticle", "published_at", "quotidienne", 3),
    ("documents / communiqués", "Document", "published_at", "quotidienne", 5),
    ("cotations obligations", "BondQuote", "quote_date", "quotidienne", 2),
    ("dividendes versés (date de détachement)", "PaidDividend", "ex_date", "ponctuelle", 0),
    ("dividendes (date de collecte)", "Dividend", "collected_at", "ponctuelle", 0),
    ("états financiers Sika (date de collecte)", "FinancialStatement", "collected_at", "ponctuelle", 0),
    ("bilans (date de collecte)", "BalanceSheet", "collected_at", "ponctuelle", 0),
    ("observations macro", "MacroObservation", "obs_date", "ponctuelle", 0),
]


def jours_ouvres(debut: date, fin: date):
    j = debut
    while j <= fin:
        if j.weekday() < 5:
            yield j
        j += timedelta(days=1)


def trous(jours_presents: set, depuis: date, fin: date, seuil: int) -> list[tuple[date, date, int]]:
    """Séries de jours ouvrés consécutifs sans donnée, de longueur >= seuil : [(premier, dernier, nombre)]."""
    out, serie = [], []
    for j in list(jours_ouvres(depuis, fin)) + [None]:
        if j is not None and j not in jours_presents:
            serie.append(j)
            continue
        if len(serie) >= seuil:
            out.append((serie[0], serie[-1], len(serie)))
        serie = []
    return out


def analyser(db, modele, colonne: str, depuis: date, mode: str, seuil: int) -> dict:
    col = getattr(modele, colonne)
    dernier = db.scalar(select(func.max(col)))
    jour = func.date(col, type_=Date)            # date(...) : valable pour une colonne Date comme pour une colonne DateTime
    jours = {d for (d,) in db.execute(select(jour).where(jour >= depuis).distinct()) if d}
    res = {"dernier": dernier, "nb_jours": len(jours)}
    if mode == "quotidienne":
        res["trous"] = trous(jours, depuis, date.today(), seuil)
    else:
        par_mois = Counter((d.year, d.month) for (d,) in db.execute(select(jour).where(jour >= depuis)) if d)
        mois, m = [], date(depuis.year, depuis.month, 1)
        while m <= date.today():
            mois.append(((m.year, m.month), par_mois.get((m.year, m.month), 0)))
            m = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
        res["par_mois"] = mois
    return res


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--depuis", default="2026-10-01", help="première date contrôlée (AAAA-MM-JJ)")
    depuis = date.fromisoformat(p.parse_args().depuis)
    if not check_connection():
        print("Base inaccessible : vérifier DATABASE_URL dans .env (projet Supabase en pause ?).")
        return 2
    aujourdhui = date.today()
    with SessionLocal() as db:
        for libelle, nom, colonne, mode, seuil in TABLES:
            modele = getattr(models, nom, None)
            if modele is None or not hasattr(modele, colonne):
                print(f"\n== {libelle} : table ou colonne `{nom}.{colonne}` introuvable (ignorée)")
                continue
            try:
                r = analyser(db, modele, colonne, depuis, mode, seuil)
            except Exception as e:  # noqa: BLE001 - une table en échec n'empêche pas les autres
                db.rollback()
                print(f"\n== {libelle} : erreur ({str(e).splitlines()[0][:100]})")
                continue
            d = r["dernier"]
            retard = f"  (retard de {(aujourdhui - (d.date() if hasattr(d, 'date') else d)).days} jours)" if d else ""
            print(f"\n== {libelle}\n   dernière date : {d}{retard}   |   jours avec données depuis {depuis} : {r['nb_jours']}")
            if mode == "quotidienne":
                if r["trous"]:
                    print(f"   jours ouvrés sans donnée (séries d'au moins {seuil}) :")
                    for a, b, n in r["trous"]:
                        print(f"     {a:%a %d/%m} -> {b:%a %d/%m}  ({n} jour{'s' if n > 1 else ''})" if n > 1 else f"     {a:%a %d/%m/%Y}")
                else:
                    print("   aucun trou")
            else:
                print("   lignes par mois : " + ", ".join(f"{a}-{m:02d}: {n}" for (a, m), n in r["par_mois"]))
                vides = [f"{a}-{m:02d}" for (a, m), n in r["par_mois"] if n == 0 and (a, m) != (aujourdhui.year, aujourdhui.month)]
                if vides:
                    print(f"   mois sans aucune ligne : {', '.join(vides)}")
        # journal de la collecte : dernière exécution et dernière exécution réussie de chaque étape
        print("\n== Étapes de collecte (journal_collecte)")
        etapes = [e for (e,) in db.execute(select(models.CollectionRun.step).distinct().order_by(models.CollectionRun.step))]
        for e in etapes:
            q = select(models.CollectionRun).where(models.CollectionRun.step == e).order_by(models.CollectionRun.started_at.desc())
            derniere = db.scalars(q.limit(1)).first()
            ok = db.scalars(q.where(models.CollectionRun.status == "ok").limit(1)).first()
            msg = (derniere.message or "").strip().splitlines()[0][:110] if derniere and derniere.status != "ok" and derniere.message else ""
            print(f"   {e:<12} dernière : {derniere.started_at:%d/%m %H:%M} ({derniere.status}, {derniere.n_items} éléments)   dernière réussie : "
                  f"{ok.started_at:%d/%m %H:%M}" if ok else f"   {e:<12} dernière : {derniere.started_at:%d/%m %H:%M} ({derniere.status})   JAMAIS RÉUSSIE", end="")
            print(f"   {msg}" if msg else "")
    return 0


if __name__ == "__main__":
    sys.exit(main())