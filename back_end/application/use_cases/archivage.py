"""Archivage des espaces verts : archiver (au lieu de supprimer), restaurer, supprimer définitivement.

Un espace archivé sort des listes, du tableau de bord, des calculs (bilans du worker, prévision, impact, tournée,
état sécheresse, zones) mais garde tout son historique : mesures, bilans, arrosages et registre sécheresse (le
registre CSV continue de lister ses arrosages : c'est la preuve demandée lors d'un contrôle).
"""
from datetime import UTC, datetime

from domain.logic.exploitation import verifier_suppression_definitive
from domain.models import EspaceVert
from domain.ports.espace_vert_repository import IEspaceVertRepository


class EspaceNonArchiveError(ValueError):
    """Restauration d'un espace qui n'est pas archivé."""


def archiver_espace(espace: EspaceVert, repo: IEspaceVertRepository, maintenant: datetime | None = None) -> EspaceVert:
    espace.archive_le = maintenant or datetime.now(UTC)
    return repo.save(espace)


def restaurer_espace(espace: EspaceVert, repo: IEspaceVertRepository) -> EspaceVert:
    if espace.archive_le is None:
        raise EspaceNonArchiveError("Cet espace n'est pas archivé.")
    espace.archive_le = None
    return repo.save(espace)


def supprimer_espace_definitivement(espace: EspaceVert, role: str, confirmation: str | None,
                                    repo: IEspaceVertRepository) -> None:
    """Lève SuppressionDefinitiveRefusee (403, 409 ou 422) si les conditions ne sont pas réunies."""
    verifier_suppression_definitive(role, espace.archive_le, espace.nom, confirmation)
    repo.supprimer_definitivement(espace)
