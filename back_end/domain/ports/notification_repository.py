from abc import ABC, abstractmethod
from collections.abc import Sequence
from datetime import datetime

from domain.models import Notification


class INotificationRepository(ABC):
    """Port d'accès aux notifications : toujours celles d'un utilisateur (état personnel)."""

    @abstractmethod
    def lister(self, user_id: int, maintenant: datetime, inclure_reportees: bool, limite: int) -> list[Notification]:
        """Les plus récentes d'abord ; sans `inclure_reportees`, celles reportées au-delà de `maintenant` sont omises.
        Espace et zones chargés d'avance (regroupement par zone sans N+1)."""

    @abstractmethod
    def get_pour_utilisateur(self, notification_id: int, user_id: int) -> Notification | None: ...

    @abstractmethod
    def alertes_du_meme_espace(self, user_id: int, espace_id: int, types: Sequence[str]) -> list[Notification]:
        """Alertes de l'utilisateur sur cet espace (types donnés), lues ou non."""

    @abstractmethod
    def marquer_toutes_lues(self, user_id: int) -> int:
        """Nombre de notifications passées à « lue »."""

    @abstractmethod
    def reports_en_cours(self, user_ids: Sequence[int], espace_id: int, types: Sequence[str],
                         maintenant: datetime) -> dict[int, datetime]:
        """Fin de report la plus lointaine encore en cours, par utilisateur, pour les alertes de cet espace."""
