from datetime import datetime

from sqlalchemy import and_, func
from sqlalchemy.orm import Session

from domain.models import ESPACE_ACTIF, ActionIrrigation, EspaceVert, Intervention
from domain.ports.action_irrigation_repository import IActionIrrigationRepository


class ActionIrrigationRepositoryImpl(IActionIrrigationRepository):
    def __init__(self, db: Session):
        self.db = db

    def get_par_intervention(self, intervention_id: int) -> ActionIrrigation | None:
        return self.db.query(ActionIrrigation).filter(ActionIrrigation.intervention_id == intervention_id).first()

    def ajouter(self, action: ActionIrrigation) -> ActionIrrigation:
        self.db.add(action)
        self.db.flush()
        return action

    def supprimer(self, action: ActionIrrigation) -> None:
        self.db.delete(action)
        self.db.flush()

    def cumul_mm(self, espace_id: int, debut: datetime, fin: datetime) -> float:
        total = (
            self.db.query(func.sum(ActionIrrigation.quantite_mm))
            .filter(ActionIrrigation.espace_id == espace_id,
                    ActionIrrigation.timestamp >= debut, ActionIrrigation.timestamp < fin)
            .scalar()
        )
        return float(total or 0.0)

    def apports_organisation(self, organisation_id: int, debut: datetime,
                             fin: datetime) -> list[tuple[int, datetime, float]]:
        litres = func.coalesce(Intervention.volume_eau_l, ActionIrrigation.quantite_mm * EspaceVert.surface_m2, 0.0)
        # Une ligne par apport (pas de regroupement SQL) : le jour métier dépend du fuseau, calculé par l'appelant
        lignes = (
            self.db.query(ActionIrrigation.espace_id, ActionIrrigation.timestamp, litres)
            .join(EspaceVert, EspaceVert.id == ActionIrrigation.espace_id)
            # Défense en profondeur : l'intervention d'origine doit porter sur le même espace
            .outerjoin(Intervention, and_(Intervention.id == ActionIrrigation.intervention_id,
                                          Intervention.espace_id == ActionIrrigation.espace_id))
            .filter(EspaceVert.organisation_id == organisation_id, ESPACE_ACTIF,
                    ActionIrrigation.timestamp >= debut, ActionIrrigation.timestamp < fin)
            .order_by(ActionIrrigation.espace_id, ActionIrrigation.timestamp)
            .all()
        )
        return [(espace_id, horodatage, float(volume or 0.0)) for espace_id, horodatage, volume in lignes]
