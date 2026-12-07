from pydantic import BaseModel


class TauxRepriseDTO(BaseModel):
    annee: int | None = None   # null : toutes années confondues
    plantations: int
    vegetaux: int
    en_garantie: int
    repris: int
    echecs: int
    remplaces: int
    issue_connue: int
    taux_reprise: float | None = None   # 0 à 1 ; null sans issue connue


class TauxReprisesDTO(BaseModel):
    par_annee: list[TauxRepriseDTO]
    ensemble: TauxRepriseDTO
    methode: str
