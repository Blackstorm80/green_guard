from typing import Literal

from pydantic import BaseModel, Field, field_validator

from domain.logic.zones import CRITERES, RAYON_MAX_KM, RAYON_MIN_KM, ZONES_MAX, ZONES_MIN


class ZoneIntelligenteRead(BaseModel):
    id: int
    nom: str
    sante_moyenne: float | None = None
    nb_espaces: int
    centroid_lat: float | None = None
    centroid_lon: float | None = None
    rayon_km: float | None = None
    granularite: str | None = None
    couleur_gauge: str


class ReconstructionZonesRead(BaseModel):
    message: str
    zones: list[str]


class ReglagesZonesSchema(BaseModel):
    """PUT /organisations/moi/zones : réglages complets du regroupement."""
    mode: Literal["auto", "fixe"] = "auto"
    rayon_max_km: float = Field(1.5, ge=RAYON_MIN_KM, le=RAYON_MAX_KM)
    nombre_zones: int = Field(5, ge=ZONES_MIN, le=ZONES_MAX)
    criteres: list[str] = Field(default_factory=lambda: ["source_eau"])
    recalcul_auto: bool = True
    notifier: bool = True

    @field_validator("criteres")
    @classmethod
    def _criteres_connus(cls, valeurs: list[str]) -> list[str]:
        inconnus = [v for v in valeurs if v not in CRITERES]
        if inconnus:
            raise ValueError(f"Critère inconnu : {', '.join(inconnus)} (attendus : {', '.join(CRITERES)}).")
        return [c for c in CRITERES if c in valeurs]


class ReglagesZonesRead(ReglagesZonesSchema):
    personnalises: bool                  # False : valeurs par défaut, jamais enregistrées
    zones: list[ZoneIntelligenteRead]    # découpage en vigueur après l'enregistrement
