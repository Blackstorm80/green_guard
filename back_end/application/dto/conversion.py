from datetime import date
from typing import Literal

from pydantic import BaseModel


class CouvertDTO(BaseModel):
    code: str
    libelle: str
    kl: float
    categorie_wucols: str


class BesoinAnnuelDTO(BaseModel):
    kl: float
    mm_par_an: float                 # ET0 annuelle × KL
    m3_par_an: float | None = None   # null sans surface connue


class Et0ReferenceDTO(BaseModel):
    valeur_mm: float
    source: Literal["bilans", "defaut"]
    jours_bilans: int                # bilans FAO-56 conservés sur les 365 derniers jours
    du: date
    au: date
    methode: str


class ScenarioConversionDTO(BaseModel):
    """Comparaison rapide de chaque couvert, mêmes hypothèses que la simulation détaillée."""
    couvert: CouvertDTO
    m3_par_an: float | None = None
    economie_m3_par_an: float | None = None
    economie_eur_par_an: float | None = None
    economie_pct: float | None = None


class SimulationConversionDTO(BaseModel):
    espace_id: int
    nom: str
    surface_m2: float | None = None
    couvert_cible: CouvertDTO
    et0_annuelle: Et0ReferenceDTO
    efficacite_arrosage: float
    type_irrigation: str | None = None
    actuel: BesoinAnnuelDTO
    apres_conversion: BesoinAnnuelDTO
    economie_mm_par_an: float
    economie_m3_par_an: float | None = None
    economie_eur_par_an: float | None = None    # 0 hors eau du réseau ; null sans surface
    economie_pct: float | None = None           # 1 − KL cible ÷ KL actuel (indépendant du climat)
    prix_m3_eur: float
    prix_m3_par_defaut: bool                    # prix jamais saisi : euros indicatifs
    source_eau: str
    texte: str
    scenarios: list[ScenarioConversionDTO]      # tous les couverts, du plus au moins gourmand
    avertissements: list[str]
    methode: str
    fiabilite: Literal["estimation"] = "estimation"
