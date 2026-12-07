from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, or_, update
from sqlalchemy.orm import Session, selectinload

from domain.logic.notifications import en_utc
from domain.models import EspaceVert, Notification
from domain.ports.notification_repository import INotificationRepository


class NotificationRepositoryImpl(INotificationRepository):
    def __init__(self, db: Session):
        self.db = db

    def lister(self, user_id: int, maintenant: datetime, inclure_reportees: bool, limite: int) -> list[Notification]:
        requete = (
            self.db.query(Notification)
            .options(selectinload(Notification.espace).selectinload(EspaceVert.zones))
            .filter(Notification.user_id == user_id)
        )
        if not inclure_reportees:
            requete = requete.filter(or_(Notification.reporte_jusqu_au.is_(None),
                                         Notification.reporte_jusqu_au <= maintenant))
        return requete.order_by(Notification.cree_le.desc(), Notification.id.desc()).limit(limite).all()

    def get_pour_utilisateur(self, notification_id: int, user_id: int) -> Notification | None:
        return (
            self.db.query(Notification)
            .options(selectinload(Notification.espace).selectinload(EspaceVert.zones))
            .filter(Notification.id == notification_id, Notification.user_id == user_id)
            .first()
        )

    def alertes_du_meme_espace(self, user_id: int, espace_id: int, types: Sequence[str]) -> list[Notification]:
        return self.db.query(Notification).filter(
            Notification.user_id == user_id, Notification.espace_id == espace_id, Notification.type.in_(types),
        ).all()

    def marquer_toutes_lues(self, user_id: int) -> int:
        resultat = self.db.execute(
            update(Notification)
            .where(Notification.user_id == user_id, Notification.est_lue.is_(False))
            .values(est_lue=True)
            .execution_options(synchronize_session=False)
        )
        return resultat.rowcount or 0

    def reports_en_cours(self, user_ids: Sequence[int], espace_id: int, types: Sequence[str],
                         maintenant: datetime) -> dict[int, datetime]:
        if not user_ids:
            return {}
        lignes = (
            self.db.query(Notification.user_id, func.max(Notification.reporte_jusqu_au))
            .filter(Notification.user_id.in_(user_ids), Notification.espace_id == espace_id,
                    Notification.type.in_(types), Notification.reporte_jusqu_au > maintenant)
            .group_by(Notification.user_id)
        )
        return {user_id: en_utc(fin) for user_id, fin in lignes if fin is not None}
