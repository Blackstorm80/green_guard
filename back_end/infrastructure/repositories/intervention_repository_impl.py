from collections.abc import Sequence
from datetime import datetime

from sqlalchemy.orm import Session

from domain.models import ESPACE_ACTIF, EspaceVert, Intervention
from domain.ports.intervention_repository import ArrosageRealise, IInterventionRepository


class InterventionRepositoryImpl(IInterventionRepository):
    def __init__(self, db: Session):
        self.db = db

    def arrosages_realises(self, organisation_id: int, debut: datetime, fin: datetime) -> list[ArrosageRealise]:
        lignes = (
            self.db.query(Intervention.id, Intervention.espace_id, Intervention.volume_eau_l, Intervention.realisee_le)
            .join(EspaceVert, EspaceVert.id == Intervention.espace_id)
            .filter(EspaceVert.organisation_id == organisation_id, ESPACE_ACTIF, Intervention.type == "arrosage",
                    Intervention.statut == "terminee", Intervention.realisee_le >= debut,
                    Intervention.realisee_le < fin)
            .order_by(Intervention.realisee_le, Intervention.id)
        )
        return [ArrosageRealise(*ligne) for ligne in lignes]

    def espaces_avec_arrosage_en_attente(self, organisation_id: int, espace_ids: Sequence[int]) -> set[int]:
        if not espace_ids:
            return set()
        lignes = (
            self.db.query(Intervention.espace_id).distinct()
            .join(EspaceVert, EspaceVert.id == Intervention.espace_id)
            .filter(EspaceVert.organisation_id == organisation_id, Intervention.espace_id.in_(espace_ids),
                    Intervention.type == "arrosage", Intervention.statut.in_(("planifiee", "en_cours")))
        )
        return {espace_id for (espace_id,) in lignes}
