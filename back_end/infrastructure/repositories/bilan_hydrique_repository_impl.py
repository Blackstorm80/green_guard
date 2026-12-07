from datetime import date

from sqlalchemy import func
from sqlalchemy.orm import Session

from domain.logic.impact import JourBilan
from domain.models import ESPACE_ACTIF, BilanHydriqueJournalier, EspaceVert
from domain.ports.bilan_hydrique_repository import IBilanHydriqueRepository


class BilanHydriqueRepositoryImpl(IBilanHydriqueRepository):
    def __init__(self, db: Session):
        self.db = db

    def _par_espace(self, espace_id: int):
        return self.db.query(BilanHydriqueJournalier).filter(BilanHydriqueJournalier.espace_id == espace_id)

    def save(self, bilan: BilanHydriqueJournalier) -> BilanHydriqueJournalier:
        self.db.add(bilan)
        self.db.commit()
        self.db.refresh(bilan)
        return bilan

    def get_by_espace_and_date(self, espace_id: int, date_bilan: date) -> BilanHydriqueJournalier | None:
        return self._par_espace(espace_id).filter(BilanHydriqueJournalier.date == date_bilan).first()

    def get_dernier_avant(self, espace_id: int, date_bilan: date) -> BilanHydriqueJournalier | None:
        return (
            self._par_espace(espace_id)
            .filter(BilanHydriqueJournalier.date < date_bilan)
            .order_by(BilanHydriqueJournalier.date.desc())
            .first()
        )

    def get_dernier_bilan_pour_espace(self, espace_id: int) -> BilanHydriqueJournalier | None:
        return self._par_espace(espace_id).order_by(BilanHydriqueJournalier.date.desc()).first()

    def get_historique_by_espace(self, espace_id: int, limit: int = 7) -> list[BilanHydriqueJournalier]:
        return self._par_espace(espace_id).order_by(BilanHydriqueJournalier.date.desc()).limit(limit).all()

    def lister_depuis(self, espace_id: int, date_debut: date) -> list[BilanHydriqueJournalier]:
        return (
            self._par_espace(espace_id)
            .filter(BilanHydriqueJournalier.date >= date_debut)
            .order_by(BilanHydriqueJournalier.date)
            .all()
        )

    def cumul_et0(self, espace_id: int, du: date, au: date) -> tuple[float, int]:
        b = BilanHydriqueJournalier
        somme, jours = (
            self.db.query(func.coalesce(func.sum(b.et0_mm), 0.0), func.count(b.et0_mm))
            .filter(b.espace_id == espace_id, b.date >= du, b.date <= au, b.et0_mm.isnot(None))
            .one()
        )
        return float(somme or 0.0), int(jours or 0)

    def lister_periode_organisation(self, organisation_id: int, du: date, au: date) -> list[tuple[int, JourBilan]]:
        # Colonnes seules (pas d'objets ORM) : un an de bilans de 200 espaces = 73 000 lignes
        b = BilanHydriqueJournalier
        lignes = (
            self.db.query(b.espace_id, b.date, b.statut_hydrique, b.indice_stress, b.stress_sanitaire, b.et0_mm,
                          b.kl, b.pluie_efficace_mm, b.etc_mm, b.taw_mm, b.raw_mm, b.epuisement_debut_mm)
            .join(EspaceVert, EspaceVert.id == b.espace_id)
            .filter(EspaceVert.organisation_id == organisation_id, ESPACE_ACTIF, b.date >= du, b.date <= au)
            .order_by(b.espace_id, b.date)
            .all()
        )
        return [
            (ligne.espace_id, JourBilan(
                jour=ligne.date, statut=ligne.statut_hydrique, indice_stress=ligne.indice_stress,
                stress_sanitaire=ligne.stress_sanitaire, et0_mm=ligne.et0_mm, kl=ligne.kl,
                pluie_efficace_mm=ligne.pluie_efficace_mm, etc_mm=ligne.etc_mm, taw_mm=ligne.taw_mm,
                raw_mm=ligne.raw_mm, epuisement_debut_mm=ligne.epuisement_debut_mm))
            for ligne in lignes
        ]
