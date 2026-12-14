from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date

from domain.models import EspaceVert


@dataclass(frozen=True)
class EspaceResume:
    id: int
    nom: str
    latitude: float
    longitude: float
    surface_m2: float | None = None
    type_irrigation: str | None = None
    debit_arrosage_l_min: float | None = None
    # Mode sécheresse : zone d'alerte de la ressource, dérogation et priorité d'arrosage
    source_eau: str = "reseau"
    date_plantation: date | None = None
    type_espace: str | None = None
    # Plantation encore en place la plus récente (dérogation si date_plantation est vide) ; commune
    date_derniere_plantation: date | None = None
    ville: str | None = None
    # Public sensible à la chaleur (priorités canicule)
    sensibilite: str = "aucune"


class IEspaceVertRepository(ABC):
    """Port d'accès aux espaces verts (seule interface de référence).

    Le périmètre est toujours l'organisation : tous ses membres partagent le même patrimoine.
    Les espaces archivés (archive_le renseignée) sont exclus, sauf demande explicite.
    """

    @abstractmethod
    def get_by_id(self, espace_id: int) -> EspaceVert | None: ...

    @abstractmethod
    def get_pour_organisation(self, espace_id: int, organisation_id: int,
                              inclure_archives: bool = False) -> EspaceVert | None:
        """Espace par id, uniquement s'il appartient à l'organisation (et s'il est actif, sauf inclure_archives)."""

    @abstractmethod
    def list_par_organisation(self, organisation_id: int) -> list[EspaceVert]:
        """Espaces actifs de l'organisation."""

    @abstractmethod
    def list_archives_par_organisation(self, organisation_id: int) -> list[EspaceVert]:
        """Espaces archivés de l'organisation, du plus récemment archivé au plus ancien."""

    @abstractmethod
    def list_resume_par_organisation(self, organisation_id: int) -> list["EspaceResume"]:
        """Vue allégée (identité, position, données d'arrosage) pour les écrans de synthèse à fort trafic."""

    @abstractmethod
    def save(self, espace: EspaceVert) -> EspaceVert: ...

    @abstractmethod
    def supprimer_definitivement(self, espace: EspaceVert) -> None:
        """Efface l'espace et, en cascade, son historique (réservé à l'administrateur, après archivage)."""
