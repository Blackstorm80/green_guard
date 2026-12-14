from datetime import date, datetime

from pydantic import BaseModel

from application.dto.canicule import EpisodeChaleurDTO


class SecheresseEspaceDTO(BaseModel):
    """Restriction du jour au point d'un espace et ce qu'elle permet (domain/logic/secheresse.py)."""
    niveau: str                     # aucune, vigilance, alerte, alerte_renforcee, crise ou inconnu
    autorise_maintenant: bool
    interdit_toute_la_journee: bool
    plage_interdite: str | None = None   # « 11:00–18:00 »
    motif: str
    derogation: str | None = None
    type_zone: str | None = None         # AEP, SOU, SUP
    zone_nom: str | None = None
    arrete_url: str | None = None
    releve_le: datetime | None = None
    releve_du: date | None = None        # date du relevé retenu (antérieure : relevé du jour manquant)
    # 0 public sensible en canicule, 1 jeunes plantations, 2 arbres, 3 massifs, 4 gazons et autres
    priorite_secheresse: int
    priorite_libelle: str
    sensibilite: str = "aucune"          # public sensible à la chaleur (école, crèche, EHPAD, hôpital, autre)
    prioritaire_canicule: bool = False   # public sensible et chaleur prévue à son point (J..J+2)


class EtatEspaceSecheresseDTO(SecheresseEspaceDTO):
    espace_id: int
    nom: str
    ville: str | None = None
    source_eau: str


class SyntheseSecheresseDTO(BaseModel):
    niveau_max: str
    par_niveau: dict[str, int]
    espaces_interdits: int          # interdits toute la journée
    espaces_avec_plage: int         # arrosage permis hors d'une plage horaire
    espaces_niveau_inconnu: int
    derniere_actualisation: datetime | None = None


class EtatSecheresseDTO(BaseModel):
    date: date
    synthese: SyntheseSecheresseDTO
    espaces: list[EtatEspaceSecheresseDTO]   # par priorité d'arrosage (canicule d'abord), puis par nom
    avertissement: str | None = None
    source: str
    # Épisode de chaleur prévu (J..J+2) au point d'un espace fréquenté par un public sensible
    canicule: EpisodeChaleurDTO | None = None


class RapportActualisationDTO(BaseModel):
    lus: int
    echecs: int
