"""Alertes actionnables (domain/logic/notifications.py) : liste enrichie, planification d'un arrosage, report.

Liste : chaque notification porte son espace, sa zone de regroupement et l'action proposée au lecteur de la
liste (planifier un arrosage, ou voir l'espace). L'interdiction sécheresse du jour et les arrosages déjà planifiés
de l'organisation sont lus en une requête chacun, quel que soit le nombre de notifications.

Planifier : dose recommandée par la prévision à 7 jours corrigée par le mode sécheresse (dose à la date limite),
sinon dose du dernier bilan (prévision indisponible) ; l'intervention elle-même est créée par l'appelant avec les
contrôles habituels (organisation, arrêté sécheresse).
"""
from collections.abc import Sequence
from datetime import UTC, datetime, tzinfo

from application.dto.capteurs import DoseRecommandeeDTO
from application.dto.notifications import ArrosagePlanifieDTO, NotificationDTO
from application.use_cases.prevision import previsions_des_lectures
from application.use_cases.secheresse import evaluer_espace, restrictions_en_vigueur
from domain.logic.arrosage import formuler_dose
from domain.logic.droits import ROLES_INTERVENTION
from domain.logic.fao56 import CRITIQUE
from domain.logic.notifications import (
    PLANIFIER_ARROSAGE,
    TYPES_ARROSAGE,
    action_possible,
    debut_arrosage_planifie,
    description_arrosage_planifie,
    en_utc,
    fin_du_report,
    libelle_zone,
)
from domain.logic.prevision import ARROSER
from domain.logic.secheresse import ReglesSecheresse, appliquer_restriction, formater_plage_texte
from domain.models import EspaceVert, Notification, User
from domain.ports.capteurs import ICapteurService
from domain.ports.intervention_repository import IInterventionRepository
from domain.ports.meteo import IMeteoService
from domain.ports.notification_repository import INotificationRepository
from domain.ports.restriction_secheresse_repository import IRestrictionSecheresseRepository


class ActionImpossibleError(ValueError):
    """L'action demandée n'est pas (ou plus) proposée pour cette notification (409, motif lisible)."""


def _dto(notification: Notification, action: str | None, en_attente: bool) -> NotificationDTO:
    espace = notification.espace
    return NotificationDTO(
        id=notification.id, message=notification.message, type=notification.type,
        espace_id=notification.espace_id, espace_nom=espace.nom if espace else None,
        zone=libelle_zone(espace.zone, [z.nom for z in espace.zones]) if espace else None,
        action_possible=action, arrosage_en_attente=en_attente,
        reporte_jusqu_au=en_utc(notification.reporte_jusqu_au) if notification.reporte_jusqu_au else None,
        is_read=notification.est_lue, created_at=en_utc(notification.cree_le),
    )


def enrichir(
    notifications: Sequence[Notification],
    user: User,
    intervention_repo: IInterventionRepository,
    restriction_repo: IRestrictionSecheresseRepository,
    regles: ReglesSecheresse,
    fuseau: tzinfo,
    maintenant: datetime | None = None,
) -> list[NotificationDTO]:
    """Notifications de `user` enrichies (espace, zone, action proposée), dans l'ordre reçu."""
    aujourd_hui = (maintenant or datetime.now(UTC)).astimezone(fuseau).date()
    espaces = {n.espace.id: n.espace for n in notifications if n.espace is not None}
    peut_intervenir = user.role in ROLES_INTERVENTION
    restrictions = restrictions_en_vigueur(list(espaces), aujourd_hui, restriction_repo) if espaces else {}
    interdits = {
        espace_id for espace_id, espace in espaces.items()
        if evaluer_espace(espace, restrictions.get(espace_id), regles, aujourd_hui).interdit_toute_la_journee
    }
    en_attente = intervention_repo.espaces_avec_arrosage_en_attente(user.organisation_id, list(espaces))
    resultat = []
    for notification in notifications:
        espace_id = notification.espace.id if notification.espace is not None else None
        action = action_possible(
            notification.type, espace_id, en_utc(notification.cree_le).astimezone(fuseau).date() == aujourd_hui,
            peut_intervenir, espace_id in interdits, espace_id in en_attente,
        )
        resultat.append(_dto(notification, action, espace_id in en_attente))
    return resultat


def lister_notifications(user: User, repo: INotificationRepository, intervention_repo: IInterventionRepository,
                         restriction_repo: IRestrictionSecheresseRepository, regles: ReglesSecheresse,
                         fuseau: tzinfo, inclure_reportees: bool, limite: int,
                         maintenant: datetime | None = None) -> list[NotificationDTO]:
    maintenant = maintenant or datetime.now(UTC)
    notifications = repo.lister(user.id, maintenant, inclure_reportees, limite)
    return enrichir(notifications, user, intervention_repo, restriction_repo, regles, fuseau, maintenant)


def preparer_arrosage(
    notification: NotificationDTO,
    espace: EspaceVert,
    capteur_service: ICapteurService,
    meteo_service: IMeteoService,
    restriction_repo: IRestrictionSecheresseRepository,
    regles: ReglesSecheresse,
    fuseau: tzinfo,
    maintenant: datetime | None = None,
) -> ArrosagePlanifieDTO:
    """Arrosage à planifier depuis une alerte qui le propose (ActionImpossibleError sinon, ou si l'espace n'a
    plus besoin d'eau d'après le dernier bilan et la prévision)."""
    if notification.action_possible != PLANIFIER_ARROSAGE:
        if notification.arrosage_en_attente:
            raise ActionImpossibleError("Un arrosage est déjà planifié ou en cours sur cet espace.")
        raise ActionImpossibleError("Cette alerte ne propose pas de planifier un arrosage (alerte d'un jour passé, "
                                    "arrosage interdit toute la journée ou rôle sans droit d'intervention).")
    maintenant = maintenant or datetime.now(UTC)
    aujourd_hui = maintenant.astimezone(fuseau).date()
    lectures = capteur_service.lectures_actuelles([espace])
    lecture = lectures[0] if lectures else None
    prevision = previsions_des_lectures([espace], lectures, meteo_service, aujourd_hui).get(espace.id)
    evaluation = evaluer_espace(espace, restrictions_en_vigueur([espace.id], aujourd_hui, restriction_repo)
                                .get(espace.id), regles, aujourd_hui)
    decision = appliquer_restriction(prevision.decision, evaluation, aujourd_hui) if prevision else None
    critique = lecture is not None and lecture.statut == CRITIQUE

    if decision is not None and decision.code == ARROSER:
        dose, date_limite = decision.dose, max(decision.date_limite or aujourd_hui, aujourd_hui)
    elif critique or decision is None:
        # Réserve critique, ou prévision indisponible pour une alerte du jour : dose du dernier bilan
        dose, date_limite = (lecture.dose_recommandee if lecture else None), aujourd_hui
    else:
        raise ActionImpossibleError(f"Plus d'arrosage à prévoir sur « {espace.nom} » d'après le dernier bilan et "
                                    f"la prévision : {decision.texte}")

    plage = formater_plage_texte(evaluation.plage) if evaluation.plage else None
    return ArrosagePlanifieDTO(
        volume_eau_l=dose.litres if dose is not None else None,
        planifiee_le=debut_arrosage_planifie(date_limite, fuseau, maintenant),
        description=description_arrosage_planifie(date_limite, aujourd_hui, formuler_dose(dose), plage)[:500],
        dose_recommandee=DoseRecommandeeDTO.model_validate(dose) if dose else None,
    )


def reporter(notification: Notification, repo: INotificationRepository, maintenant: datetime | None = None) -> int:
    """Masque l'alerte 24 h, avec les autres alertes d'arrosage de l'utilisateur sur le même espace (sinon une
    alerte plus ancienne du même espace resterait affichée). Renvoie le nombre d'alertes reportées."""
    fin = fin_du_report(maintenant or datetime.now(UTC))
    alertes = [notification]
    if notification.espace_id is not None and notification.type in TYPES_ARROSAGE:
        alertes += [n for n in repo.alertes_du_meme_espace(notification.user_id, notification.espace_id,
                                                            TYPES_ARROSAGE) if n.id != notification.id]
    for alerte in alertes:
        alerte.reporte_jusqu_au = fin
    return len(alertes)
