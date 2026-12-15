r"""Collecte les cours EN COURS DE SÉANCE (page « actions cotées » de Sika) puis écrit la clôture.

    python -m scripts.collect_live                              # séance du jour : toutes les 30 s de 09:00 à 15:30 (heure d'Abidjan = UTC)
    python -m scripts.collect_live --interval 60 --fin 15:30
    python -m scripts.collect_live --une-fois                   # un seul instantané (test), n'écrit pas la clôture
    python -m scripts.collect_live --sans-cloture               # n'écrit pas le cours de clôture dans cours_marche

Lancer avant l'ouverture : le script attend l'heure de début et boucle jusqu'à l'heure de fin. À chaque changement, le cours de la
séance du jour est réécrit avec la dernière valeur (cours_marche) ; la collecte de 17 h le confirme ou le corrige. Ne tourne pas le week-end.
Une ligne par titre n'est écrite que si le dernier cours ou le volume a changé.
Avant le premier lancement : python -m scripts.init_db   (crée la table cours_intraday)
"""
import argparse
import logging
import time
from datetime import datetime, timezone

from app.collectors.http import Fetcher
from app.collectors.live import URL_QUOTES, close_session, parse_all, save_snapshot
from app.config import setup_logging
from app.database import SessionLocal, check_connection

log = logging.getLogger("collect_live")


def _hm(texte: str) -> tuple[int, int]:
    h, m = texte.split(":")
    return int(h), int(m)


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def main() -> None:
    setup_logging()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--interval", type=int, default=30, help="secondes entre deux lectures (30 par défaut, 15 minimum)")
    ap.add_argument("--debut", default="09:00", help="heure UTC d'ouverture")
    ap.add_argument("--fin", default="15:30", help="heure UTC de fin de séance")
    ap.add_argument("--une-fois", action="store_true")
    ap.add_argument("--sans-cloture", action="store_true")
    ap.add_argument("--duree-max", type=int, default=0,
                    help="minutes maximum avant de s'arrêter proprement (0 = sans limite ; utile sous GitHub Actions, limité à 6 h)")
    a = ap.parse_args()
    if a.interval < 15:
        raise SystemExit("Intervalle minimal : 15 s (le site n'est pas à nous : restons polis).")
    if not check_connection():
        raise SystemExit("Base inaccessible : vérifie DATABASE_URL dans .env.")
    fetcher = Fetcher()
    fetcher.timeout = 20
    h0, h1 = _hm(a.debut), _hm(a.fin)
    derniers: list[dict] = []
    t0 = _now()

    def _temps_ecoule() -> bool:
        return a.duree_max > 0 and (_now() - t0).total_seconds() >= a.duree_max * 60

    if not a.une_fois:
        n = _now()
        if n.weekday() >= 5:
            log.info("Pas de séance aujourd'hui (week-end) : rien à collecter.")
            return
        if (n.hour, n.minute) >= h1:
            log.info("Séance du jour déjà terminée (%02d:%02d UTC) : rien à collecter.", *h1)
            return
        while (n.hour, n.minute) < h0:
            if _temps_ecoule():
                log.info("Durée maximale atteinte avant l'ouverture : arrêt.")
                return
            log.info("Attente de l'ouverture (%02d:%02d UTC)…", *h0)
            time.sleep(min(60, a.interval))
            n = _now()
    while True:
        now = _now()
        if not a.une_fois and ((now.hour, now.minute) >= h1 or _temps_ecoule()):
            break
        try:
            quotes = parse_all(fetcher.get(URL_QUOTES).text)
            if not quotes:
                log.warning("Page lue mais aucune cotation trouvée (structure changée ?)")
            else:
                derniers = quotes
                with SessionLocal() as db:
                    n_new = save_snapshot(db, quotes, now)
                    if n_new and not a.une_fois and not a.sans_cloture:   # la séance du jour est réécrite à chaque changement (dernière valeur)
                        close_session(db, quotes, now.date())
                log.info("%s : %d titres et indices lus, %d changement(s) enregistré(s)", now.strftime("%H:%M:%S"), len(quotes), n_new)
        except Exception as err:  # noqa: BLE001 - une coupure ne doit pas arrêter la séance
            log.warning("Lecture ignorée : %s", str(err).splitlines()[0][:160])
        if a.une_fois:
            return
        time.sleep(a.interval)
    if derniers and not a.sans_cloture:
        with SessionLocal() as db:
            n = close_session(db, derniers, _now().date())
        log.info("Clôture : %d titres écrits dans cours_marche (source sika_live).", n)
    log.info("Séance terminée.")


if __name__ == "__main__":
    main()
