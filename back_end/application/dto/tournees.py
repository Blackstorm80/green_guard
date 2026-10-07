from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from application.dto.canicule import EpisodeChaleurDTO


class PointDTO(BaseModel):
    latitude: float
    longitude: float


class ArretTourneeDTO(BaseModel):
    ordre: int                      # rang de passage dans toute la tournée
    rotation: int
    espace_id: int
    nom: str
    ville: str | None = None
    latitude: float
    longitude: float
    # Dose du jour (retour à la capacité au champ) : litres null sans surface, minutes null sans débit
    litres: float | None = None
    mm: float | None = None
    minutes: float | None = None
    statut_hydrique: str
    motif: str                      # décision de la prévision, ou réserve critique
    date_limite: date | None = None
    criticite: int                  # 0 critique aujourd'hui, 1 à arroser aujourd'hui, 2 demain au plus tard
    criticite_libelle: str
    # 0 public sensible en canicule, 1 jeunes plantations, 2 arbres, 3 massifs, 4 gazons et autres
    priorite_secheresse: int
    priorite_libelle: str
    niveau_secheresse: str
    plage_interdite: str | None = None   # « 11:00–18:00 » : arroser en dehors
    derogation: str | None = None
    distance_depuis_precedent_km: float
    depasse_citerne: bool = False
    pleins_necessaires: int | None = None
    deja_arrose_aujourd_hui_l: float | None = None   # arrosages déjà réalisés aujourd'hui sur l'espace
    sensibilite: str = "aucune"          # public sensible à la chaleur (école, crèche, EHPAD, hôpital, autre)
    sensibilite_libelle: str = "Aucune"
    prioritaire_canicule: bool = False   # public sensible et chaleur prévue (J..J+2) : servi en premier
    temperature_max_c: float | None = None   # maximum prévu sur J..J+2 au point de l'arrêt, s'il atteint le seuil


class RotationDTO(BaseModel):
    numero: int
    depart: PointDTO
    volume_l: float
    distance_km: float
    retour_depot_km: float | None = None
    arrets: list[ArretTourneeDTO]


class EspaceExcluDTO(BaseModel):
    espace_id: int
    nom: str
    motif: str


class ArrosageFaitDTO(BaseModel):
    intervention_id: int
    espace_id: int
    nom: str
    volume_l: float | None = None
    realisee_le: datetime


class TourneeDTO(BaseModel):
    date: date
    depart: PointDTO | None = None            # dépôt de l'organisation ; null : départ du premier arrêt
    source_depart: Literal["depot", "premier_arret"]
    capacite_citerne_l: float | None = None
    nb_arrets: int
    volume_total_l: float                     # arrêts sans volume connu non compris
    distance_totale_km: float                 # à vol d'oiseau, retours au dépôt compris
    rotations: list[RotationDTO]
    exclus: list[EspaceExcluDTO]              # besoin d'eau, mais arrosage interdit aujourd'hui
    faits: list[ArrosageFaitDTO]              # arrosages déjà réalisés aujourd'hui
    avertissements: list[str]
    methode: str
    # Épisode de chaleur prévu (J..J+2) et espaces fréquentés par un public sensible concernés
    canicule: EpisodeChaleurDTO | None = None
