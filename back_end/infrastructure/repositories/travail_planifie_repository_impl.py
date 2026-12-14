from datetime import datetime

from sqlalchemy.orm import Session

from domain.logic.exploitation import EN_COURS
from domain.models import TravailPlanifie

LONGUEUR_MAX_MESSAGE = 500


class TravailPlanifieRepositoryImpl:
    """Signal de vie des tâches planifiées (table de l'instance, hors RLS : aucune donnée d'organisation)."""

    def __init__(self, db: Session):
        self.db = db

    def lire(self, nom: str) -> TravailPlanifie | None:
        return self.db.get(TravailPlanifie, nom)

    def _ligne(self, nom: str) -> TravailPlanifie:
        travail = self.lire(nom)
        if travail is None:
            travail = TravailPlanifie(nom=nom, espaces_traites=0, espaces_ignores=0)
            self.db.add(travail)
        return travail

    def debut(self, nom: str, maintenant: datetime) -> None:
        """Début d'un passage : la fin et les compteurs du passage précédent restent lisibles."""
        travail = self._ligne(nom)
        travail.dernier_debut = maintenant
        travail.dernier_statut = EN_COURS

    def fin(self, nom: str, maintenant: datetime, statut: str, espaces_traites: int, espaces_ignores: int,
            message: str | None) -> None:
        travail = self._ligne(nom)
        travail.derniere_fin = maintenant
        travail.dernier_statut = statut
        travail.espaces_traites = espaces_traites
        travail.espaces_ignores = espaces_ignores
        travail.message = message[:LONGUEUR_MAX_MESSAGE] if message else None
