"""Télécharge l'historique des cours (titres + indices) depuis l'API de Sika Finance -> CSV.

Version corrigée du script d'origine de Rio :
  * tickers corrigés (doublons retirés ; HFC, IBIC, SICB, SGBF inexistants à la BRVM retirés ;
    ORGT -> .tg ; ajout de ECOC, ETIT, LNBB, NTLC, SEMC, STBC, vérifiés sur la liste officielle BRVM) ;
  * indices ajoutés (codes déjà acceptés par l'API dans le CSV existant) + BRVM Prestige / BRVM-SP
    dont le code exact est à découvrir : plusieurs variantes sont essayées automatiquement ;
  * suffixe pays incertain -> variantes essayées automatiquement, le code retenu est affiché ;
  * reprise après interruption (un fichier cache par ticker), nouvelle tentative sur erreur réseau ;
  * vérification SSL activée par défaut (`--insecure` pour la désactiver en dernier recours) ;
  * pas de calcul d'indicateurs ici : la plateforme les calcule (app/features) sans fuite du futur.

Exemples (depuis platform_brvm_ia) :
    ..\\.venv\\Scripts\\python.exe -m scripts.download_sika_history --tickers SNTS.sn --start 2025-01-01
    ..\\.venv\\Scripts\\python.exe -m scripts.download_sika_history --start 1998-09-16
    ..\\.venv\\Scripts\\python.exe -m scripts.import_history --csv data\\raw\\brvm_historique_sika.csv

À vérifier : les conditions d'utilisation de Sika Finance pour cet usage. Les requêtes restent espacées.
"""
from __future__ import annotations

import argparse
import logging
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import requests

from app.config import PROJECT_ROOT

log = logging.getLogger("sika_history")

BASE_URL = "https://www.sikafinance.com"
CHUNK_DAYS = 88          # l'API limite la taille de la période demandée
PAUSE_SECONDS = 0.3
OPENING_DATE = "1998-09-16"  # ouverture de la BRVM

# --- Titres : (code, suffixes pays à essayer dans l'ordre) -----------------------------------
# Suffixe sûr = un seul élément (déjà présent dans le CSV). Suffixe incertain = plusieurs candidats.
SECURITIES: dict[str, list[str]] = {
    # déjà présents dans le CSV existant
    **{code: [sfx] for code, sfx in [
        ("ABJC", "ci"), ("BBGC", "ci"), ("BICB", "bj"), ("BICC", "ci"), ("BNBC", "ci"), ("BOAB", "bj"),
        ("BOABF", "bf"), ("BOAC", "ci"), ("BOAM", "ml"), ("BOAN", "ne"), ("BOAS", "sn"), ("CABC", "ci"),
        ("CBIBF", "bf"), ("CFAC", "ci"), ("CIEC", "ci"), ("FTSC", "ci"), ("NEIC", "ci"), ("NSBC", "ci"),
        ("ONTBF", "bf"), ("ORAC", "ci"), ("PALC", "ci"), ("PRSC", "ci"), ("SAFC", "ci"), ("SCRC", "ci"),
        ("SDCC", "ci"), ("SDSC", "ci"), ("SGBC", "ci"), ("SHEC", "ci"), ("SIBC", "ci"), ("SICC", "ci"),
        ("SIVC", "ci"), ("SLBC", "ci"), ("SMBC", "ci"), ("SNTS", "sn"), ("SOGC", "ci"), ("SPHC", "ci"),
        ("STAC", "ci"), ("TTLC", "ci"), ("TTLS", "sn"), ("UNLC", "ci"), ("UNXC", "ci")]},
    # cotés à la BRVM mais absents de l'ancien CSV : suffixe probable en premier, puis variantes
    "ECOC": ["ci", "tg"], "ETIT": ["tg", "ci"], "LNBB": ["bj", "ci"], "NTLC": ["ci"],
    "SEMC": ["ci"], "STBC": ["ci"], "ORGT": ["tg", "ci"],
}

# --- Indices : (code principal, variantes à essayer si le principal ne renvoie rien) ---------
INDICES: dict[str, list[str]] = {
    "BRVMC": [], "BRVM30": [], "BRVMAG": [], "BRVMAS": [],
    "BRVM-CB": [], "BRVM-CD": [], "BRVM-EN": [], "BRVM-IN": [], "BRVM-SF": [], "BRVM-TEL": [],
    "BRVM-SP": [],                                                      # services publics (BRVMSP : 3 lignes seulement, ancien code)
    "BRVMPR": ["BRVM-PR", "BRVM-PRES", "BRVMPRES", "BRVM-PRESTIGE"],   # BRVM Prestige (code de la page Sika : BRVMPR)
    "BRVMPA": [],                                                       # BRVM Principal (testé 27/11/2026 : 64 lignes)
    "CAPIBRVM": [],                                                     # capitalisation boursière BRVM (Sika)
    "SIKAIDX": [], "SIKATR": [],                                        # indices calculés par Sika (pas par la BRVM)
    # Anciens indices sectoriels : historique journalier jusqu'au 31/12/2025 (vérifié 27/11/2026), aucune séance depuis.
    "BRVMTR": [], "BRVMDI": [], "BRVMFI": [], "BRVMIN": [],
}
# Note API : une requête journalière est limitée à 3 mois (erreur « toolong » au-delà) ; xperiod (0/7/30/91/365) fixe la périodicité.


def candidates(code: str) -> list[str]:
    """Tickers à essayer pour un titre ou un indice, dans l'ordre."""
    if code in SECURITIES:
        return [f"{code}.{sfx}" for sfx in SECURITIES[code]]
    return [code, *INDICES[code]]


def make_session(insecure: bool = False) -> requests.Session:
    s = requests.Session()
    s.headers.update({
        # En-têtes du script d'origine (appel XHR attendu par l'API du site).
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
        "Content-Type": "application/json;charset=UTF-8",
        "Referer": f"{BASE_URL}/", "Origin": BASE_URL,
    })
    s.verify = not insecure
    if insecure:
        import urllib3
        urllib3.disable_warnings()
    return s


def get_chunk(session: requests.Session, ticker: str, d1: str, d2: str, retries: int = 3) -> pd.DataFrame | None:
    """Une tranche [d1, d2] pour un ticker. None si rien (ou erreur après `retries` essais)."""
    for attempt in range(1, retries + 1):
        try:
            resp = session.post(f"{BASE_URL}/api/general/GetHistos",
                                json={"ticker": ticker, "datedeb": d1, "datefin": d2}, timeout=30)
            if resp.status_code in (403, 429):
                raise PermissionError(f"HTTP {resp.status_code} : accès refusé/limité par le site — arrêt, "
                                      "ne pas insister (vérifier les conditions d'usage).")
            resp.raise_for_status()
            data = resp.json()
            if data.get("error") or not data.get("lst"):
                return None
            return pd.DataFrame(data["lst"])
        except PermissionError:
            raise
        except (requests.RequestException, ValueError) as err:
            log.warning("%s %s->%s tentative %d/%d : %s", ticker, d1, d2, attempt, retries, err)
            time.sleep(2 * attempt)
    return None


def get_full_history(session: requests.Session, ticker: str, start: str, end: str) -> pd.DataFrame | None:
    chunks, current, stop = [], datetime.strptime(start, "%Y-%m-%d"), datetime.strptime(end, "%Y-%m-%d")
    while current < stop:
        chunk_end = min(current + timedelta(days=CHUNK_DAYS), stop)
        df = get_chunk(session, ticker, current.strftime("%Y-%m-%d"), chunk_end.strftime("%Y-%m-%d"))
        if df is not None and len(df):
            chunks.append(df)
        current = chunk_end + timedelta(days=1)
        time.sleep(PAUSE_SECONDS)
    if not chunks:
        return None
    out = pd.concat(chunks, ignore_index=True)
    out["ticker"] = ticker
    out["date_parsed"] = pd.to_datetime(out["Date"], format="%d/%m/%Y", errors="coerce")
    return (out.dropna(subset=["date_parsed"]).drop_duplicates(subset=["ticker", "date_parsed"])
               .sort_values("date_parsed").reset_index(drop=True))


def resolve_and_download(session, code: str, start: str, end: str) -> pd.DataFrame | None:
    """Essaie les variantes de ticker : une courte sonde récente, puis l'historique complet."""
    probe_start = (date.fromisoformat(end) - timedelta(days=CHUNK_DAYS)).isoformat()
    for ticker in candidates(code):
        if get_chunk(session, ticker, probe_start, end) is None:
            # Pas de cours récents : titre/indice peut être radié ; on tente quand même l'historique complet
            # seulement pour la 1re variante (évite des centaines d'appels inutiles).
            if ticker != candidates(code)[0]:
                continue
        df = get_full_history(session, ticker, start, end)
        if df is not None:
            return df
    return None


def merge_into_existing(new: pd.DataFrame, out_path: Path) -> pd.DataFrame:
    """Un téléchargement partiel (ex. --tickers SNTS) ne doit pas effacer les autres titres du CSV de sortie :
    on remplace seulement les lignes des codes retéléchargés."""
    if not out_path.exists():
        return new
    old = pd.read_csv(out_path, parse_dates=["date_parsed"])
    keep = old[~old["ticker"].str.upper().isin(new["ticker"].str.upper())]
    return pd.concat([keep, new], ignore_index=True)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--tickers", nargs="+", help="codes à télécharger (ex. SNTS BRVMC) ; défaut : tout")
    p.add_argument("--start", default=OPENING_DATE, help=f"AAAA-MM-JJ (défaut {OPENING_DATE})")
    p.add_argument("--end", default=date.today().isoformat())
    p.add_argument("--output", default=str(PROJECT_ROOT.parent / "data" / "raw" / "brvm_historique_sika.csv"))
    p.add_argument("--refresh", action="store_true", help="ignore le cache et retélécharge")
    p.add_argument("--insecure", action="store_true", help="désactive la vérification SSL (dernier recours)")
    a = p.parse_args()

    codes = [c.split(".")[0].upper() if c.split(".")[0].upper() in SECURITIES else c.upper()
             for c in (a.tickers or [*SECURITIES, *INDICES])]
    unknown = [c for c in codes if c not in SECURITIES and c not in INDICES]
    if unknown:
        raise SystemExit(f"Code(s) inconnu(s) : {unknown}")

    out_path = Path(a.output)
    cache = out_path.parent / "sika_cache"
    cache.mkdir(parents=True, exist_ok=True)
    session = make_session(a.insecure)

    frames, missing = [], []
    for n, code in enumerate(codes, 1):
        # Cache « historique complet » = {code}.csv ; une plage partielle (--start) a son propre fichier,
        # pour qu'un test court ne soit jamais pris pour l'historique complet.
        cache_file = cache / (f"{code}.csv" if a.start == OPENING_DATE else f"{code}__{a.start}.csv")
        if cache_file.exists() and not a.refresh:
            frames.append(pd.read_csv(cache_file, parse_dates=["date_parsed"]))
            print(f"[{n}/{len(codes)}] {code:9s} cache ({len(frames[-1])} lignes)")
            continue
        df = resolve_and_download(session, code, a.start, a.end)
        if df is None:
            missing.append(code)
            print(f"[{n}/{len(codes)}] {code:9s} AUCUNE DONNÉE (code ou suffixe à corriger)")
            continue
        df.to_csv(cache_file, index=False, encoding="utf-8-sig")
        frames.append(df)
        print(f"[{n}/{len(codes)}] {code:9s} -> {df['ticker'].iloc[0]:10s} {len(df)} lignes "
              f"({df['date_parsed'].min().date()} -> {df['date_parsed'].max().date()})")

    if not frames:
        raise SystemExit("Aucune donnée récupérée.")
    full = pd.concat(frames, ignore_index=True)
    full = merge_into_existing(full, out_path)
    full = full.sort_values(["ticker", "date_parsed"])
    full.to_csv(out_path, index=False, encoding="utf-8-sig")
    print(f"\n{len(full):,} lignes, {full['ticker'].nunique()} codes -> {out_path}")
    print("Sans données :", missing or "aucun")


if __name__ == "__main__":
    main()
