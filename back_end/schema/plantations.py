from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator

from config import settings
from domain.logic.plantations import garantie_a_constater
from schema.espaces_verts import _plantation_passee

StatutPlantation = Literal["en_garantie", "reprise", "echec", "remplacee"]
NOMBRE_MAX = 100_000
DATE_MIN = date(1900, 1, 1)
DATE_MAX = date(2100, 12, 31)


def _libelle(valeur: str | None) -> str | None:
    if valeur is not None and not valeur.strip():
        raise ValueError("le libellé de l'espèce ne peut pas être vide")
    return valeur.strip() if valeur is not None else None


class PlantationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    espece_libelle: str = Field(..., min_length=1, max_length=200)
    nombre: int = Field(1, ge=1, le=NOMBRE_MAX)
    date_plantation: date = Field(..., ge=DATE_MIN)
    # Absente : un an après la plantation (garantie de reprise usuelle)
    fin_garantie: date | None = Field(None, ge=DATE_MIN, le=DATE_MAX)
    statut: StatutPlantation = "en_garantie"
    notes: str | None = Field(None, max_length=2000)

    _espece = field_validator("espece_libelle")(_libelle)
    _date_plantation = field_validator("date_plantation")(_plantation_passee)

    @model_validator(mode="after")
    def _garantie_apres_plantation(self):
        if self.fin_garantie is not None and self.fin_garantie < self.date_plantation:
            raise ValueError("la fin de garantie ne peut pas précéder la date de plantation")
        return self


class PlantationUpdate(BaseModel):
    """Mise à jour partielle. Technicien : statut seulement (constat de reprise ou d'échec sur le terrain)."""
    model_config = ConfigDict(extra="forbid")

    espece_libelle: str | None = Field(None, min_length=1, max_length=200)
    nombre: int | None = Field(None, ge=1, le=NOMBRE_MAX)
    date_plantation: date | None = Field(None, ge=DATE_MIN)
    fin_garantie: date | None = Field(None, ge=DATE_MIN, le=DATE_MAX)
    statut: StatutPlantation | None = None
    notes: str | None = Field(None, max_length=2000)

    _espece = field_validator("espece_libelle")(_libelle)
    _date_plantation = field_validator("date_plantation")(_plantation_passee)

    @field_validator("espece_libelle", "nombre", "date_plantation", "fin_garantie", "statut")
    @classmethod
    def _obligatoire(cls, valeur):
        if valeur is None:
            raise ValueError("ce champ ne peut pas être vidé")
        return valeur


class PlantationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    espace_id: int
    espece_libelle: str
    nombre: int
    date_plantation: date
    fin_garantie: date
    statut: str
    notes: str | None = None
    cree_le: datetime | None = None
    cree_par: int | None = None

    @computed_field
    @property
    def garantie_a_constater(self) -> bool:
        """Garantie échue, reprise pas encore constatée."""
        return garantie_a_constater(self.statut, self.fin_garantie, datetime.now(settings.fuseau).date())


class PlantationOrganisationRead(PlantationRead):
    espace_nom: str
