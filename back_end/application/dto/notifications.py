from datetime import datetime

from pydantic import BaseModel

from application.dto.capteurs import DoseRecommandeeDTO


class NotificationDTO(BaseModel):
    """Notification enrichie : espace, zone de regroupement, action proposée, report en cours.
    `is_read` et `created_at` gardent leur nom d'origine (contrat front)."""
    id: int
    message: str
    type: str
    espace_id: int | None = None
    espace_nom: str | None = None
    zone: str | None = None                    # zone saisie sur l'espace, sinon sa zone intelligente
    action_possible: str | None = None         # planifier_arrosage, voir ; None sans espace
    arrosage_en_attente: bool = False          # un arrosage est déjà planifié ou en cours sur l'espace
    reporte_jusqu_au: datetime | None = None   # masquée jusqu'à cet instant (« Reporter 24 h »)
    is_read: bool
    created_at: datetime


class ToutMarquerLuDTO(BaseModel):
    marquees: int


class ArrosagePlanifieDTO(BaseModel):
    """Plan d'un arrosage créé depuis une alerte (dose recommandée, début prévu)."""
    volume_eau_l: float | None = None
    planifiee_le: datetime | None = None
    description: str
    dose_recommandee: DoseRecommandeeDTO | None = None
