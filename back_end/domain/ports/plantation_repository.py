from abc import ABC, abstractmethod

from domain.logic.plantations import LignePlantation
from domain.models import Plantation


class IPlantationRepository(ABC):
    """Port d'accès aux plantations ; le périmètre est toujours l'organisation, via l'espace."""

    @abstractmethod
    def lister_par_espace(self, espace_id: int) -> list[Plantation]: ...

    @abstractmethod
    def lister_par_organisation(self, organisation_id: int, statut: str | None = None) -> list[Plantation]: ...

    @abstractmethod
    def get_pour_espace(self, plantation_id: int, espace_id: int) -> Plantation | None:
        """Plantation par id, uniquement si elle appartient à l'espace (déjà contrôlé sur l'organisation)."""

    @abstractmethod
    def lignes_taux(self, organisation_id: int) -> list[LignePlantation]:
        """Année de plantation, statut et nombre de végétaux de chaque plantation de l'organisation."""

    @abstractmethod
    def ajouter(self, plantation: Plantation) -> None: ...

    @abstractmethod
    def supprimer(self, plantation: Plantation) -> None: ...

    @abstractmethod
    def valider(self) -> None: ...
