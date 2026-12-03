"""Planificateur : lance tout seul la collecte en direct et la collecte du soir, sans intervention.

    python -m scripts.planificateur            # reste actif en permanence (laisser tourner)
    python -m scripts.planificateur --montrer  # affiche ce qui serait lancé maintenant, sans rien lancer

Horaires en UTC (= heure d'Abidjan), du lundi au vendredi :
  - 08:55  collecte en direct (scripts.collect_live) : cours et indices toutes les 30 s jusqu'à 15:30, puis clôture du jour ;
  - 17:00  collecte officielle du soir (scripts.collect_daily) : cours officiels, actualités, documents, dividendes.
Démarré en cours de séance, le direct est lancé tout de suite ; s'il s'arrête avant 15:30 (erreur réseau), il est relancé (5 fois max).
Aucune dépendance en plus : c'est le même programme qui servira de « worker » sur un serveur. Journal : logs/planificateur.log.
"""
import argparse
import logging
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import date, datetime, time as hm, timezone
from pathlib import Path

LIVE_DEBUT, LIVE_FIN, SOIR = hm(8, 55), hm(15, 30), hm(17, 0)
SOIR_LIMITE = hm(23, 0)          # au-delà, on ne rattrape plus la collecte du soir
RELANCES_MAX = 5
log = logging.getLogger("planificateur")


@dataclass
class Etat:
    live_jour: date | None = None      # jour où le direct a été lancé
    live_relances: int = 0
    soir_jour: date | None = None      # jour où la collecte du soir a été lancée
    live_proc: subprocess.Popen | None = field(default=None, repr=False)
    soir_proc: subprocess.Popen | None = field(default=None, repr=False)


def taches_dues(now: datetime, etat: Etat, live_actif: bool) -> list[str]:
    """Quelles tâches lancer à cet instant (UTC naïf ou aware). Pure : testable sans rien lancer."""
    if now.weekday() >= 5:
        return []
    t, jour, dues = now.time(), now.date(), []
    if LIVE_DEBUT <= t < LIVE_FIN and not live_actif:
        if etat.live_jour != jour:
            dues.append("live")
        elif etat.live_relances < RELANCES_MAX:     # arrêté trop tôt : on relance
            dues.append("live")
    if SOIR <= t < SOIR_LIMITE and etat.soir_jour != jour:
        dues.append("soir")
    return dues


def _lancer(module: str, *args: str) -> subprocess.Popen:
    Path("logs").mkdir(exist_ok=True)
    out = open(Path("logs") / f"{module.split('.')[-1]}.log", "a", encoding="utf-8")
    return subprocess.Popen([sys.executable, "-m", module, *args], stdout=out, stderr=subprocess.STDOUT)


def tick(now: datetime, etat: Etat) -> list[str]:
    live_actif = etat.live_proc is not None and etat.live_proc.poll() is None
    lances = []
    for t in taches_dues(now, etat, live_actif):
        if t == "live":
            if etat.live_jour == now.date():
                etat.live_relances += 1
            else:
                etat.live_jour, etat.live_relances = now.date(), 0
            etat.live_proc = _lancer("scripts.collect_live")
        else:
            etat.soir_jour, etat.soir_proc = now.date(), _lancer("scripts.collect_daily")
        log.info("lancé : %s", t)
        lances.append(t)
    return lances


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--montrer", action="store_true")
    a = ap.parse_args()
    Path("logs").mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.FileHandler("logs/planificateur.log", encoding="utf-8"), logging.StreamHandler()])
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if a.montrer:
        print(f"{now:%A %H:%M} UTC : tâches dues = {taches_dues(now, Etat(), False) or 'aucune'}")
        return
    log.info("Planificateur démarré (UTC %s). Direct 08:55-15:30 et collecte du soir 17:00, lundi-vendredi.", now.strftime("%H:%M"))
    etat = Etat()
    while True:
        try:
            tick(datetime.now(timezone.utc).replace(tzinfo=None), etat)
        except Exception:               # le planificateur ne doit jamais s'arrêter
            log.exception("erreur dans le planificateur (on continue)")
        time.sleep(20)


if __name__ == "__main__":
    main()
