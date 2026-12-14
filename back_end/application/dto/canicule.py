from datetime import date

from pydantic import BaseModel


class CaniculeEspaceDTO(BaseModel):
    """Chaleur prévue au point d'un espace sur J..J+2 (domain/logic/canicule.py)."""
    texte: str                       # « Épisode de chaleur prévu : 35 °C attendus demain (seuil 33 °C). »
    jour: date                       # premier jour au seuil ou au-delà
    temperature_max_c: float         # maximum prévu sur J..J+2
    jour_le_plus_chaud: date
    jours: list[date]                # jours au seuil ou au-delà
    seuil_c: float
    sensibilite: str                 # aucune, ecole, creche, ehpad, hopital, autre
    sensibilite_libelle: str
    prioritaire: bool                # public sensible : arrosage servi en premier


class EspacePrioritaireCaniculeDTO(BaseModel):
    espace_id: int
    nom: str
    ville: str | None = None
    sensibilite: str
    sensibilite_libelle: str
    temperature_max_c: float
    jour_le_plus_chaud: date
    statut_hydrique: str | None = None   # dernier bilan (tableau de bord)


class EpisodeChaleurDTO(BaseModel):
    """Épisode de chaleur prévu sur au moins un espace de l'organisation (tableau de bord, tournée)."""
    texte: str
    jour: date                       # premier jour au seuil, tous espaces confondus
    temperature_max_c: float         # maximum prévu, tous espaces confondus
    jour_le_plus_chaud: date
    seuil_c: float
    espaces_concernes: int           # espaces dont le point atteint le seuil
    # Espaces fréquentés par un public sensible où la chaleur est prévue : servis en premier
    espaces_prioritaires: list[EspacePrioritaireCaniculeDTO]
    methode: str
