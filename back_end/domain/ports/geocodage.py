from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass


class GeocodageIndisponibleError(Exception):
    """Le service de géocodage n'a pas répondu, ou sa réponse est inexploitable."""


@dataclass(frozen=True)
class DemandeGeocodage:
    """Une adresse à géocoder ; `cle` relie la réponse à la demande (numéro de ligne du fichier importé)."""
    cle: str
    adresse: str | None = None
    commune: str | None = None
    code_postal: str | None = None


@dataclass(frozen=True)
class ResultatGeocodage:
    """Position trouvée (WGS84) et confiance du service (score de 0 à 1) ; trouve=False : adresse introuvable."""
    trouve: bool
    latitude: float | None = None
    longitude: float | None = None
    score: float | None = None
    libelle: str | None = None
    # housenumber (numéro), street (voie), locality (lieu-dit), municipality (centre de la commune)
    type_resultat: str | None = None
    commune: str | None = None


class IGeocodageService(ABC):
    @abstractmethod
    def geocoder(self, demandes: Sequence[DemandeGeocodage]) -> dict[str, ResultatGeocodage]:
        """Résultat par clé de demande (une clé absente vaut « introuvable »).

        Lève GeocodageIndisponibleError si le service n'a pas répondu ou si sa réponse est inexploitable.
        """
