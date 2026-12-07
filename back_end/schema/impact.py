"""Paramètres du rapport d'impact d'une organisation (organisations.parametres["impact"])."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from domain.logic.impact import (
    MOIS_DEBUT_SAISON_DEFAUT,
    MOIS_FIN_SAISON_DEFAUT,
    PRIX_M3_DEFAUT_EUR,
    PRIX_M3_MAX_EUR,
    REFERENCE_MM_SEMAINE,
    REFERENCE_MM_SEMAINE_MAX,
    REFERENCE_VOLUME_ANNUEL_MAX,
)


class ReferenceArrosageSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["mm_semaine", "volume_annuel_m3"] = Field(
        ..., description="mm_semaine : hauteur d'eau versée par semaine en saison ; volume_annuel_m3 : volume "
                         "annuel historique (factures, compteurs)")
    valeur: float = Field(..., gt=0, le=REFERENCE_VOLUME_ANNUEL_MAX, examples=[25])

    @model_validator(mode="after")
    def _bornee(self):
        if self.type == REFERENCE_MM_SEMAINE and self.valeur > REFERENCE_MM_SEMAINE_MAX:
            raise ValueError(f"au plus {REFERENCE_MM_SEMAINE_MAX:.0f} mm par semaine")
        return self


class SaisonSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mois_debut: int = Field(MOIS_DEBUT_SAISON_DEFAUT, ge=1, le=12)
    mois_fin: int = Field(MOIS_FIN_SAISON_DEFAUT, ge=1, le=12)


class ParametresImpactSchema(BaseModel):
    """Prix du m³, pratique d'arrosage d'avant GreenGuard (référence des économies) et saison d'arrosage."""
    model_config = ConfigDict(extra="forbid")

    prix_m3_eur: float = Field(PRIX_M3_DEFAUT_EUR, gt=0, le=PRIX_M3_MAX_EUR,
                               description="Prix payé par m³ (défaut 3,50 € : ordre de grandeur)")
    reference_arrosage: ReferenceArrosageSchema | None = Field(
        None, description="null : non renseignée, les économies sont alors une estimation")
    saison: SaisonSchema = Field(default_factory=SaisonSchema)


class ParametresImpactRead(BaseModel):
    prix_m3_eur: float
    reference_arrosage: ReferenceArrosageSchema | None = None
    saison: SaisonSchema
    personnalises: bool        # false : valeurs par défaut
    note_prix: str
