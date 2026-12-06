"""Service worker (ADR-5) : exécute les tâches planifiées hors du processus API.

Lancement : `python worker.py` (service `worker` de docker-compose).
Tâches (infrastructure/jobs/planification.py) : bilan hydrique et alertes chaque heure ; point du matin par
e-mail chaque jour à POINT_DU_MATIN_HEURE (rattrapé au démarrage s'il est déjà passé, avant midi).
Un seul worker doit tourner : les API peuvent ainsi passer à plusieurs instances
sans exécuter le job en double.
"""
import logging

from apscheduler.schedulers.blocking import BlockingScheduler

from config import settings
from infrastructure.jobs.mise_a_jour_capteurs import INTERVALLE_MINUTES, run_update
from infrastructure.jobs.planification import planifier_taches, point_du_matin_a_rattraper
from infrastructure.jobs.point_du_matin import run_point_du_matin
from infrastructure.logging_config import configurer_logs
from infrastructure.services.meteo_open_meteo import avertir_licence_meteo
from infrastructure.suivi_erreurs import initialiser_suivi_erreurs

logger = logging.getLogger("greenguard.worker")


def main() -> None:
    configurer_logs(settings.log_level, settings.log_format)
    initialiser_suivi_erreurs("worker")
    avertir_licence_meteo()
    scheduler = BlockingScheduler(timezone="UTC")
    planifier_taches(scheduler)
    logger.info("Worker démarré : premier passage immédiat, puis toutes les %d min ; point du matin chaque jour "
                "à %d h (%s).", INTERVALLE_MINUTES, settings.point_du_matin_heure, settings.fuseau_horaire)
    run_update()
    if point_du_matin_a_rattraper():
        run_point_du_matin()
    scheduler.start()


if __name__ == "__main__":
    main()
