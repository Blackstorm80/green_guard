"""Notifications personnelles : alertes actionnables (planifier un arrosage, reporter 24 h), tout marquer comme lu,
et désabonnement du point du matin depuis le lien d'un e-mail.

Droits : chaque utilisateur ne voit et ne modifie que SES notifications (404 sinon, sans révéler leur existence).
Lire, marquer lu, reporter : état personnel, ouvert à tous les rôles (lecteur compris). Planifier crée une
intervention : technicien, gestionnaire, administrateur (403 pour le lecteur).
Exception justifiée : POST /desabonnement est public (le lien est ouvert depuis une messagerie, sans session) ;
le jeton signé du lien tient lieu d'autorisation et ne permet que de se désabonner.
"""
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from api.deps.auth import exiger_role, get_current_user
from api.deps.rate_limit import RateLimiter
from api.v1.endpoints.capteurs import get_capteur_service
from api.v1.endpoints.interventions import enregistrer_nouvelle_intervention
from api.v1.endpoints.meteo import get_meteo_service
from api.v1.endpoints.secheresse import get_vigieau_service
from application.dto.notifications import NotificationDTO, ToutMarquerLuDTO
from application.use_cases.notifications import (
    ActionImpossibleError,
    enrichir,
    lister_notifications,
    preparer_arrosage,
    reporter,
)
from config import settings
from domain.logic.droits import ROLES_INTERVENTION
from domain.logic.secheresse import regles_depuis_parametres
from domain.models import Notification, User
from domain.ports.meteo import IMeteoService
from domain.ports.vigieau import IVigieauService
from infrastructure.database import get_db
from infrastructure.repositories.espace_vert_repository_impl import EspaceVertRepositoryImpl
from infrastructure.repositories.intervention_repository_impl import InterventionRepositoryImpl
from infrastructure.repositories.notification_repository_impl import NotificationRepositoryImpl
from infrastructure.repositories.restriction_secheresse_repository_impl import RestrictionSecheresseRepositoryImpl
from infrastructure.rls import contournement_rls
from infrastructure.services.capteur_hybrid_service import CapteurHybridService
from infrastructure.services.jeton_desabonnement import JetonInvalideError, lire_jeton
from schema.interventions import VOLUME_MAX_L, InterventionCreate, InterventionRead

router = APIRouter()
intervenant = exiger_role(*ROLES_INTERVENTION)
# Désabonnement public : un essai de jetons à la chaîne est inutile (signés), mais coûte une vérification
limiteur_desabonnement = RateLimiter(max_requetes=20, fenetre_s=600)
LONGUEUR_MAX_JETON = 1000


class ArrosagePlanifieDepuisAlerte(BaseModel):
    intervention: InterventionRead
    notification: NotificationDTO


class ReportDTO(BaseModel):
    notification: NotificationDTO
    reportees: int          # alertes masquées (celle-ci et les autres alertes d'arrosage du même espace)


class Desabonnement(BaseModel):
    jeton: str = Field(..., min_length=1, max_length=LONGUEUR_MAX_JETON)


class EtatDesabonnement(BaseModel):
    point_du_matin: bool


def _enrichir(db: Session, user: User, notifications: list[Notification]) -> list[NotificationDTO]:
    return enrichir(notifications, user, InterventionRepositoryImpl(db), RestrictionSecheresseRepositoryImpl(db),
                    regles_depuis_parametres(user.organisation.parametres), settings.fuseau)


def _notification(db: Session, notification_id: int, user: User) -> Notification:
    notification = NotificationRepositoryImpl(db).get_pour_utilisateur(notification_id, user.id)
    if notification is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification non trouvée")
    return notification


@router.get("/", response_model=list[NotificationDTO])
def get_notifications(
    reportees: bool = Query(False, description="Inclure les alertes reportées (« Reporter 24 h ») encore masquées"),
    limite: int = Query(200, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Notifications de l'utilisateur connecté, les plus récentes en premier, avec l'espace concerné, sa zone
    (regroupement) et l'action proposée : `planifier_arrosage` (alerte d'arrosage du jour, technicien et plus,
    arrosage permis et pas déjà planifié) ou `voir`."""
    return lister_notifications(
        current_user, NotificationRepositoryImpl(db), InterventionRepositoryImpl(db),
        RestrictionSecheresseRepositoryImpl(db), regles_depuis_parametres(current_user.organisation.parametres),
        settings.fuseau, reportees, limite,
    )


@router.post("/tout-marquer-lu", response_model=ToutMarquerLuDTO)
def tout_marquer_lu(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Marque comme lues toutes les notifications de l'utilisateur (reportées comprises)."""
    marquees = NotificationRepositoryImpl(db).marquer_toutes_lues(current_user.id)
    db.commit()
    return ToutMarquerLuDTO(marquees=marquees)


@router.post("/desabonnement", response_model=EtatDesabonnement, dependencies=[Depends(limiteur_desabonnement)])
def se_desabonner(data: Desabonnement, db: Session = Depends(get_db)):
    """Désactive le point du matin du compte désigné par le jeton signé du lien de l'e-mail (sans session).
    Réponse identique que le compte soit déjà désabonné ou non ; 400 si le lien est invalide ou expiré."""
    try:
        user_id, _ = lire_jeton(data.jeton)
    except JetonInvalideError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None
    # Aucune session, donc aucune organisation connue : seule écriture hors contexte RLS, limitée à ce compte
    with contournement_rls(db):
        user = db.get(User, user_id)
        if user is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                                detail="Lien de désabonnement invalide ou expiré.")
        user.point_du_matin = False
        db.commit()
    return EtatDesabonnement(point_du_matin=False)


@router.post("/{notification_id}/mark-as-read", response_model=NotificationDTO)
def mark_notification_as_read(
    notification_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Marque une notification comme lue. État personnel : ouvert à tous les rôles, lecteur compris."""
    notification = _notification(db, notification_id, current_user)
    if not notification.est_lue:
        notification.est_lue = True
        db.commit()
    return _enrichir(db, current_user, [notification])[0]


@router.post("/{notification_id}/reporter", response_model=ReportDTO)
def reporter_notification(
    notification_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """« Reporter 24 h » : masque l'alerte (et les autres alertes d'arrosage du même espace) pendant 24 h ; les
    alertes de cet espace émises par le worker d'ici là naissent déjà reportées. Ouvert à tous les rôles."""
    notification = _notification(db, notification_id, current_user)
    reportees = reporter(notification, NotificationRepositoryImpl(db))
    db.commit()
    return ReportDTO(notification=_enrichir(db, current_user, [notification])[0], reportees=reportees)


@router.post("/{notification_id}/planifier", response_model=ArrosagePlanifieDepuisAlerte,
             status_code=status.HTTP_201_CREATED)
def planifier_arrosage(
    notification_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(intervenant),
    capteurs: CapteurHybridService = Depends(get_capteur_service),
    meteo: IMeteoService = Depends(get_meteo_service),
    vigieau: IVigieauService = Depends(get_vigieau_service),
):
    """Crée l'intervention d'arrosage planifiée proposée par l'alerte, avec la dose recommandée (litres), puis
    marque l'alerte lue. 404 : notification d'un autre utilisateur ou espace hors organisation ; 409 : action non
    proposée (déjà planifié, alerte d'un jour passé, arrosage interdit, plus de besoin), motif dans `detail`."""
    notification = _notification(db, notification_id, current_user)
    espace = (EspaceVertRepositoryImpl(db).get_pour_organisation(notification.espace_id, current_user.organisation_id)
              if notification.espace_id is not None else None)
    if espace is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Espace vert introuvable")
    try:
        plan = preparer_arrosage(
            _enrichir(db, current_user, [notification])[0], espace, capteurs, meteo,
            RestrictionSecheresseRepositoryImpl(db), regles_depuis_parametres(current_user.organisation.parametres),
            settings.fuseau, datetime.now(UTC),
        )
    except ActionImpossibleError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from None
    volume = plan.volume_eau_l if plan.volume_eau_l is not None and plan.volume_eau_l <= VOLUME_MAX_L else None
    intervention = enregistrer_nouvelle_intervention(
        db, InterventionCreate(espace_id=espace.id, type="arrosage", statut="planifiee", volume_eau_l=volume,
                               planifiee_le=plan.planifiee_le, description=plan.description),
        current_user, meteo, vigieau,
    )
    notification = _notification(db, notification_id, current_user)
    notification.est_lue = True
    db.commit()
    return ArrosagePlanifieDepuisAlerte(intervention=InterventionRead.model_validate(intervention),
                                        notification=_enrichir(db, current_user, [notification])[0])
