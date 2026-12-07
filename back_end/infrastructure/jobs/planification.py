"""Tâches planifiées : celles du worker (worker.py) et du scheduler intégré à l'API en développement (main.py)."""
from datetime import UTC, datetime

from config import settings
from infrastructure.jobs.mise_a_jour_capteurs import INTERVALLE_MINUTES, run_update
from infrastructure.jobs.point_du_matin import run_point_du_matin

# Scheduler occupé à l'heure prévue (passage horaire en cours) : le point du matin part dès qu'il se libère
RETARD_TOLERE_POINT_DU_MATIN_S = 3600
# Démarré après l'heure prévue mais avant midi : le point du jour est rattrapé (un seul envoi par jour et par abonné)
HEURE_LIMITE_RATTRAPAGE = 12


def planifier_taches(scheduler) -> None:
    scheduler.add_job(run_update, "interval", minutes=INTERVALLE_MINUTES, id="mise_a_jour_capteurs",
                      max_instances=1, coalesce=True)
    scheduler.add_job(run_point_du_matin, "cron", hour=settings.point_du_matin_heure, minute=0,
                      timezone=settings.fuseau, id="point_du_matin", max_instances=1, coalesce=True,
                      misfire_grace_time=RETARD_TOLERE_POINT_DU_MATIN_S)


def point_du_matin_a_rattraper(maintenant: datetime | None = None) -> bool:
    heure = (maintenant or datetime.now(UTC)).astimezone(settings.fuseau).hour
    return settings.point_du_matin_heure <= heure < max(HEURE_LIMITE_RATTRAPAGE, settings.point_du_matin_heure + 1)
