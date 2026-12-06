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
