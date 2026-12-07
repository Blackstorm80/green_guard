from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from api.deps.auth import get_current_user
from application.dto.notifications import NotificationDTO
from application.use_cases.notifications import lister_notifications
from config import settings
from domain import models
from domain.logic.secheresse import regles_depuis_parametres
from infrastructure.database import get_db
from infrastructure.repositories.intervention_repository_impl import InterventionRepositoryImpl
from infrastructure.repositories.notification_repository_impl import NotificationRepositoryImpl
from infrastructure.repositories.restriction_secheresse_repository_impl import RestrictionSecheresseRepositoryImpl
from schema import utilisateurs as user_schema

router = APIRouter()


@router.get("/me", response_model=user_schema.User)
def read_current_user(current_user: models.User = Depends(get_current_user)):
    """Profil de l'utilisateur authentifié (dont ses préférences : `point_du_matin`)."""
    return current_user


@router.put("/me/preferences", response_model=user_schema.User)
def update_preferences(
    data: user_schema.PreferencesUpdate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Préférences personnelles, ouvertes à tous les rôles : point du matin par e-mail (récapitulatif quotidien)."""
    for champ, valeur in data.model_dump(exclude_none=True).items():
        setattr(current_user, champ, valeur)
    db.commit()
    db.refresh(current_user)
    return current_user


@router.get("/me/notifications", response_model=list[NotificationDTO])
def read_user_notifications(
    limit: int = Query(10, ge=1, le=100),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Dernières notifications de l'utilisateur (hors alertes reportées), enrichies comme GET /notifications/."""
    return lister_notifications(
        current_user, NotificationRepositoryImpl(db), InterventionRepositoryImpl(db),
        RestrictionSecheresseRepositoryImpl(db), regles_depuis_parametres(current_user.organisation.parametres),
        settings.fuseau, False, limit,
    )
