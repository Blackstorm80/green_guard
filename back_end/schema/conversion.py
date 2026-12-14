from typing import Literal

from pydantic import BaseModel, ConfigDict

# Couverts cibles du simulateur de conversion (domain/logic/conversion.py)
CouvertCible = Literal["gazon", "prairie_fauche_tardive", "massif_sec", "paillage_arbustif"]


class SimulationConversionDemande(BaseModel):
    model_config = ConfigDict(extra="forbid")

    couvert_cible: CouvertCible
