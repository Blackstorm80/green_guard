from abc import ABC, abstractmethod
from collections.abc import Sequence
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

    @abstractmethod
    def espaces_avec_arrosage_en_attente(self, organisation_id: int, espace_ids: Sequence[int]) -> set[int]:
        """Espaces (parmi ceux donnés) ayant un arrosage planifié ou en cours, pas encore terminé."""
