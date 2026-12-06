from sqlalchemy.orm import Session, contains_eager

from domain.logic.plantations import LignePlantation
from domain.models import ESPACE_ACTIF, EspaceVert, Plantation
from domain.ports.plantation_repository import IPlantationRepository


class PlantationRepositoryImpl(IPlantationRepository):
    def __init__(self, db: Session):
        self.db = db

    def lister_par_espace(self, espace_id: int) -> list[Plantation]:
        return (
            self.db.query(Plantation).filter(Plantation.espace_id == espace_id)
            .order_by(Plantation.date_plantation.desc(), Plantation.id.desc()).all()
        )

    def lister_par_organisation(self, organisation_id: int, statut: str | None = None) -> list[Plantation]:
        requete = (
            self.db.query(Plantation).join(Plantation.espace).options(contains_eager(Plantation.espace))
            .filter(EspaceVert.organisation_id == organisation_id, ESPACE_ACTIF)
        )
        if statut is not None:
            requete = requete.filter(Plantation.statut == statut)
        return requete.order_by(Plantation.date_plantation.desc(), Plantation.id.desc()).all()

    def get_pour_espace(self, plantation_id: int, espace_id: int) -> Plantation | None:
        return (
            self.db.query(Plantation)
            .filter(Plantation.id == plantation_id, Plantation.espace_id == espace_id).first()
        )

    def lignes_taux(self, organisation_id: int) -> list[LignePlantation]:
        lignes = (
            self.db.query(Plantation.date_plantation, Plantation.statut, Plantation.nombre)
            .join(EspaceVert, EspaceVert.id == Plantation.espace_id)
            .filter(EspaceVert.organisation_id == organisation_id, ESPACE_ACTIF)
        )
        return [LignePlantation(annee=jour.year, statut=statut, nombre=nombre) for jour, statut, nombre in lignes]

    def ajouter(self, plantation: Plantation) -> None:
        self.db.add(plantation)

    def supprimer(self, plantation: Plantation) -> None:
        self.db.delete(plantation)

    def valider(self) -> None:
        self.db.commit()
