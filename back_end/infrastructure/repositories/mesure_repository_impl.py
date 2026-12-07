from datetime import datetime

from sqlalchemy.orm import Session

from domain.logic.exploitation import SOURCE_MODELE
from domain.models import Mesure


class MesureRepositoryImpl:
    def __init__(self, db: Session):
        self.db = db

    def enregistrer_mesure_modele(self, espace_id: int, debut_jour: datetime, fin_jour: datetime,
                                  maintenant: datetime, temperature: float | None, humidite_sol: float | None,
                                  humidite_air: float | None) -> Mesure:
        """Une seule mesure « modèle » par espace et par jour métier : celle du jour est mise à jour (valeurs et
        horodatage du dernier passage), sinon créée. Le job horaire n'ajoute donc plus 24 lignes calculées par jour.

        Lecture puis écriture dans la transaction du worker (une seule instance, ADR-5) : aucun écrivain concurrent.
        S'il en reste plusieurs pour le jour (mesures horaires d'avant la migration 0009), la plus récente est tenue.
        """
        mesure = (
            self.db.query(Mesure)
            .filter(Mesure.espace_id == espace_id, Mesure.source == SOURCE_MODELE,
                    Mesure.timestamp >= debut_jour, Mesure.timestamp < fin_jour)
            .order_by(Mesure.timestamp.desc(), Mesure.id.desc())
            .first()
        )
        if mesure is None:
            mesure = Mesure(espace_id=espace_id, source=SOURCE_MODELE)
            self.db.add(mesure)
        mesure.temperature = temperature
        mesure.humidite_sol = humidite_sol
        mesure.humidite_air = humidite_air
        mesure.timestamp = maintenant
        return mesure
