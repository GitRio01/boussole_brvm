"""Complète la base avec l'historique « Sika puis Richebourse », SANS toucher à ce qui existe déjà.

Règle : une ligne du fichier n'est insérée que si le couple (titre, date) est ABSENT de la base.
Aucune ligne existante n'est modifiée ni supprimée, donc les séances plus récentes de la base
(collecte quotidienne) sont conservées.

    python -m scripts.charger_historique                 # SIMULATION : n'écrit rien, affiche ce qui serait ajouté
    python -m scripts.charger_historique --appliquer     # écrit les lignes manquantes
    python -m scripts.charger_historique --csv autre.csv --creer-instruments

Option --remplacer-sika : remplace aussi les prix existants par ceux de Sika (jamais les volumes), sauf pour les titres dont l'échelle de prix
diffère entre base et fichier.

Garde-fous : les lignes Richebourse d'avant Sika des titres dont les niveaux de prix diffèrent entre les deux
sources (rapport_raccord.csv, raccord « NIVEAUX DIFFÉRENTS ») ne sont jamais insérées.
"""
import argparse
from pathlib import Path

import pandas as pd
from sqlalchemy import select

from app.config import setup_logging, settings
from app.database import SessionLocal, check_connection
from app.models import Instrument, MarketPrice, utcnow
from app.pipeline.loaders import _insert_for, _records, ensure_instruments, MAX_SQL_PARAMS
from app.pipeline.validation import clean_prices, normalize_ticker

DEFAUT = "data/raw/brvm_historique_sika_puis_richbourse.csv"


def main() -> None:
    setup_logging()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--csv", default=DEFAUT, help=f"fichier à charger (défaut : {DEFAUT}, relatif à la racine du dépôt parent)")
    p.add_argument("--appliquer", action="store_true", help="écrit réellement (sans cette option : simulation)")
    p.add_argument("--creer-instruments", action="store_true", help="crée les titres absents de la base (sinon leurs lignes sont ignorées)")
    p.add_argument("--remplacer-sika", action="store_true",
                   help="REMPLACE aussi les PRIX existants (open/high/low/close) par ceux de Sika du fichier (Sika prioritaire sur les jours qu'il couvre) ; les volumes ne sont pas touchés. "
                        "Les titres dont l'échelle de prix diffère entre base et fichier sont laissés intacts (voir --seuil-echelle)")
    p.add_argument("--seuil-echelle", type=float, default=0.05,
                   help="un titre est laissé intact si plus de cette part de ses clôtures communes diffère de plus de 10 %% (défaut 0,05)")
    a = p.parse_args()
    if not check_connection():
        raise SystemExit("Connexion impossible à la base. Vérifiez DATABASE_URL (.env).")

    # --- fichier -------------------------------------------------------------------------------------------------------
    path = Path(a.csv)
    if not path.is_absolute():
        path = next((b / a.csv for b in (Path.cwd(), settings.resolve(".").parent) if (b / a.csv).exists()), path)
    if not path.exists():
        raise SystemExit(f"Fichier introuvable : {path}")
    raw = pd.read_csv(path, encoding="utf-8-sig")
    clean, rap = clean_prices(raw.drop(columns=["segment"], errors="ignore"))
    print(f"Fichier : {path.name} | {rap.rows_in} lignes lues, {rap.rows_out} valides.")

    # garde-fou : raccords à niveaux différents -> on n'insère pas leur segment Richebourse d'avant Sika
    rr = path.parent / "rapport_raccord.csv"
    exclus = set()
    if rr.exists():
        r = pd.read_csv(rr, encoding="utf-8-sig")
        exclus = {normalize_ticker(t) for t in r.loc[r["raccord"].str.startswith("NIVEAUX"), "ticker"]}
    masque = clean["ticker"].isin(exclus) & (clean["source"] == "richbourse")
    if masque.any():
        print(f"Ignorées (niveaux de prix différents entre sources) : {int(masque.sum())} lignes de {sorted(exclus)}")
    clean = clean[~masque]

    # --- base --------------------------------------------------------------------------------------------------------------
    with SessionLocal() as db:
        existants = pd.DataFrame(db.execute(
            select(Instrument.ticker, MarketPrice.session_date, MarketPrice.close, MarketPrice.id, MarketPrice.open,
                   MarketPrice.high, MarketPrice.low, MarketPrice.volume, MarketPrice.source)
            .join(MarketPrice, MarketPrice.instrument_id == Instrument.id)).all(),
            columns=["ticker", "session_date", "close", "id", "open", "high", "low", "volume", "source"])
        existants["session_date"] = pd.to_datetime(existants["session_date"])
        print(f"Base : {len(existants)} lignes, dernière séance {existants.session_date.max().date() if len(existants) else '-'}")
        cle = lambda d: d["ticker"].astype(str).str.upper() + "|" + d["session_date"].dt.strftime("%Y-%m-%d")
        deja = set(cle(existants))
        nouveaux = clean[~cle(clean).isin(deja)].copy()

        connus = {t for (t,) in db.execute(select(Instrument.ticker))}
        absents = sorted(set(nouveaux["ticker"]) - connus)
        if absents and not a.creer_instruments:
            print(f"Titres du fichier absents de la base (lignes ignorées, --creer-instruments pour les créer) : {absents}")
            nouveaux = nouveaux[~nouveaux["ticker"].isin(absents)]

        # variation % des nouvelles lignes : calculée dans la série complète (base + nouvelles), jamais écrite sur l'existant
        tout = pd.concat([existants[["ticker", "session_date", "close"]].assign(nv=False),
                          nouveaux[["ticker", "session_date", "close"]].assign(nv=True)]).sort_values(["ticker", "session_date"])
        tout["variation"] = tout.groupby("ticker")["close"].pct_change() * 100
        var = tout[tout.nv].set_index(["ticker", "session_date"])["variation"]
        nouveaux["variation"] = [var.get((t, d)) for t, d in zip(nouveaux["ticker"], nouveaux["session_date"])]

        print(f"\n=== À AJOUTER : {len(nouveaux)} lignes (déjà présentes, non touchées : {len(clean) - len(nouveaux) - int(clean['ticker'].isin(absents).sum())}) ===")
        if len(nouveaux):
            print(nouveaux.groupby("source").size().rename("lignes par source").to_string())
            print(nouveaux.groupby(nouveaux.session_date.dt.year).size().rename("par année").to_string())
            print(nouveaux.groupby("ticker").size().sort_values(ascending=False).head(10).rename("titres les plus concernés").to_string())
        plus_recent = existants[existants.session_date > clean.session_date.max()]
        print(f"Lignes de la base plus récentes que le fichier (conservées) : {len(plus_recent)}")

        # --- remplacement des cours existants par Sika (option) ---------------------------------------------------------
        maj = pd.DataFrame()
        if a.remplacer_sika:
            sk = clean[clean["source"] == "sika"].copy()
            sk["k"] = cle(sk)
            ex = existants.assign(k=cle(existants))
            j = sk.merge(ex, on="k", suffixes=("_f", "_b"))
            j["ecart"] = (j["close_f"] / j["close_b"] - 1).abs()
            part = j.groupby("ticker_f")["ecart"].apply(lambda x: float((x > 0.10).mean()))
            echelle = sorted(part[part > a.seuil_echelle].index)
            print(f"\n=== REMPLACEMENT PAR SIKA ===\nTitres laissés intacts (échelle de prix différente entre base et fichier, part > {a.seuil_echelle:.0%} de clôtures à plus de 10 % d'écart) : {echelle}")
            j = j[~j["ticker_f"].isin(echelle)]
            diff = pd.Series(False, index=j.index)
            for c in ("open", "high", "low", "close"):
                diff |= ~(j[f"{c}_f"].eq(j[f"{c}_b"]) | (j[f"{c}_f"].isna() & j[f"{c}_b"].isna()))
            nvol = int(j["volume_f"].astype("float").ne(j["volume_b"].astype("float")).sum())
            print(f"Information : {nvol} volumes diffèrent entre base et fichier sur ces lignes. Les volumes ne sont PAS modifiés (à trancher séparément).")
            maj = j[diff].copy()
            print(f"Lignes de la base à remplacer : {len(maj)} (sur {len(j)} lignes Sika communes dans les titres traités)")
            if len(maj):
                e = maj["ecart"]
                print(f"  écart de clôture : < 1 % : {int((e < 0.01).sum())} | 1-10 % : {int(((e >= 0.01) & (e <= 0.10)).sum())} | > 10 % : {int((e > 0.10).sum())}")
                print(maj.groupby("ticker_f").size().sort_values(ascending=False).head(10).rename("titres les plus concernés").to_string())

        if not a.appliquer:
            print("\nSIMULATION : rien n'a été écrit. Relancer avec --appliquer pour écrire.")
            return
        if nouveaux.empty and maj.empty:
            print("Rien à écrire.")
            return

        ids =ensure_instruments(db, sorted(nouveaux["ticker"].unique())) if a.creer_instruments else \
            {t: i for t, i in db.execute(select(Instrument.ticker, Instrument.id))}
        df = nouveaux.copy()
        df["instrument_id"] = df["ticker"].map(ids)
        df["session_date"] = df["session_date"].dt.date
        df["volume"] = df["volume"].astype("int64")
        df["collected_at"] = utcnow()
        cols = ["instrument_id", "session_date", "open", "high", "low", "close", "volume", "variation", "source", "collected_at"]
        records = _records(df[cols])
        insert, chunk, n = _insert_for(db), max(1, MAX_SQL_PARAMS // len(cols)), 0
        for i in range(0, len(records), chunk):
            res = db.execute(insert(MarketPrice.__table__).values(records[i:i + chunk]).on_conflict_do_nothing(
                index_elements=["instrument_id", "session_date"]))
            n += res.rowcount or 0
        db.commit()
        print(f"\nAjouté : {n} lignes (sur {len(records)} proposées ; les doublons éventuels sont ignorés).")

        if len(maj):
            from sqlalchemy import bindparam, update
            t = MarketPrice.__table__
            nn = lambda v: None if pd.isna(v) else float(v)
            lots = [{"b_id": int(r.id), "p_open": nn(r.open_f), "p_high": nn(r.high_f), "p_low": nn(r.low_f), "p_close": float(r.close_f),
                     "p_src": "sika (prix)", "p_at": utcnow()} for r in maj.itertuples()]
            db.execute(update(t).where(t.c.id == bindparam("b_id")).values(
                open=bindparam("p_open"), high=bindparam("p_high"), low=bindparam("p_low"), close=bindparam("p_close"),
                source=bindparam("p_src"), collected_at=bindparam("p_at")), lots)
            # variation % recalculée sur les titres touchés (les clôtures ont changé), séance par séance dans la base
            titres = sorted(maj["ticker_f"].unique())
            tot = 0
            for tk in titres:
                rows = db.execute(select(MarketPrice.id, MarketPrice.close, MarketPrice.variation).join(Instrument, Instrument.id == MarketPrice.instrument_id)
                                  .where(Instrument.ticker == tk).order_by(MarketPrice.session_date)).all()
                s = pd.DataFrame(rows, columns=["id", "close", "variation"])
                s["nv"] = s["close"].pct_change() * 100
                ch = s[(s["nv"].notna() & (s["variation"].isna() | ((s["nv"] - s["variation"]).abs() > 1e-6)))]
                if len(ch):
                    db.execute(update(t).where(t.c.id == bindparam("b_id")).values(variation=bindparam("p_var")),
                               [{"b_id": int(i), "p_var": float(v)} for i, v in zip(ch["id"], ch["nv"])])
                    tot += len(ch)
            db.commit()
            print(f"Remplacé par Sika : {len(lots)} lignes ({len(titres)} titres) ; variation recalculée sur {tot} lignes.")


if __name__ == "__main__":
    main()
