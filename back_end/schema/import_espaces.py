from datetime import date
from typing import Literal

from pydantic import BaseModel


class LigneImportRead(BaseModel):
    numero: int                                    # ligne du fichier (l'en-tête est la ligne 1)
    statut: Literal["valide", "erreur"]
    nom: str | None = None
    adresse: str | None = None
    code_postal: str | None = None
    commune: str | None = None
    secteur: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    origine_position: Literal["fichier", "geocodage"] | None = None
    geocodage_score: float | None = None
    geocodage_libelle: str | None = None
    surface_m2: float | None = None
    type_espace: str | None = None
    type_sol: str | None = None
    profondeur_racinaire: float | None = None
    source_eau: str | None = None
    sensibilite: str | None = None
    date_plantation: date | None = None
    erreurs: list[str]
    avertissements: list[str]
    espace_id: int | None = None                   # validation : espace créé


class ResumeImportRead(BaseModel):
    total: int
    valides: int
    avec_erreur: int
    avec_avertissement: int
    crees: int


class GeocodageImportRead(BaseModel):
    demandes: int
    trouves: int
    indisponible: bool
    source: str


class RapportImportRead(BaseModel):
    mode: Literal["apercu", "validation"]
    encodage: str
    separateur: str                                # point-virgule, virgule ou tabulation
    colonnes_reconnues: dict[str, str]             # colonne GreenGuard → en-tête du fichier
    colonnes_ignorees: list[str]
    geocodage: GeocodageImportRead
    resume: ResumeImportRead
    lignes: list[LigneImportRead]
