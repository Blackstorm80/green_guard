from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class ArrosageRealise:
    intervention_id: int
    espace_id: int
    volume_l: float | None
    realisee_le: datetime


class IInterventionRepository(ABC):
    """Port de lecture des interventions, limitée aux espaces de l'organisation."""

    @abstractmethod
    def arrosages_realises(self, organisation_id: int, debut: datetime, fin: datetime) -> list[ArrosageRealise]:
        """Arrosages terminés dont la réalisation tombe dans [debut, fin[, par date de réalisation."""
