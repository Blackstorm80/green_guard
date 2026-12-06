from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from api.deps.auth import get_current_user
from api.v1.endpoints.capteurs import get_capteur_service
from application.dto.capteurs import DiagnosticDTO
from application.dto.exploitation import DisponibiliteDTO, EtatWorkerDTO
from application.use_cases.bilans_hydriques import diagnostiquer_espace
from application.use_cases.exploitation import disponibilite, etat_worker
from application.use_cases.secheresse import evaluer_espace, restrictions_en_vigueur
from config import settings
from domain.logic.droits import ROLES_ADMINISTRATION
from domain.logic.secheresse import regles_depuis_parametres
from domain.models import User
from infrastructure.database import get_db
from infrastructure.repositories.bilan_hydrique_repository_impl import BilanHydriqueRepositoryImpl
from infrastructure.repositories.espace_vert_repository_impl import EspaceVertRepositoryImpl
from infrastructure.repositories.restriction_secheresse_repository_impl import RestrictionSecheresseRepositoryImpl
from infrastructure.repositories.travail_planifie_repository_impl import TravailPlanifieRepositoryImpl
from infrastructure.services.capteur_hybrid_service import CapteurHybridService

router = APIRouter()


def administrateur(current_user: User = Depends(get_current_user)) -> User:
    """Administrateur d'une organisation ou de la plateforme."""
    if current_user.role not in ROLES_ADMINISTRATION and not current_user.est_superadmin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permissions insuffisantes")
    return current_user


class DiagnosticRequest(BaseModel):
    espace_id: int


@router.get("/live", tags=["Supervision"])
def liveness():
    """Sonde de vie (aucune dépendance)."""
    return {"status": "ok"}


@router.get("/ready", tags=["Supervision"], response_model=DisponibiliteDTO)
def readiness(db: Session = Depends(get_db)):
    """Sonde de disponibilité : 503 si la base est injoignable. Elle porte aussi l'âge du dernier passage du worker :
    `status` vaut « degrade » au-delà de 2 h (ou après un passage en échec), sans faire échouer la sonde (200).

    Publique (sondes de l'orchestrateur, sans session) : ni compteur ni message, seulement l'état et l'âge."""
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Base de données indisponible"
        ) from None
    return disponibilite(TravailPlanifieRepositoryImpl(db), datetime.now(UTC))


@router.get("/worker", tags=["Supervision"], response_model=EtatWorkerDTO)
def etat_du_worker(db: Session = Depends(get_db), current_user: User = Depends(administrateur)):
    """Signal de vie détaillé du worker (administrateur) : dernier début, dernière fin, statut, âge.

    Les compteurs d'espaces et le message couvrent toutes les organisations de l'instance : ils ne sont servis qu'à
    l'administrateur de la plateforme (`est_superadmin`), jamais à l'administrateur d'une seule organisation."""
    return etat_worker(TravailPlanifieRepositoryImpl(db), datetime.now(UTC),
                       detail_instance=bool(current_user.est_superadmin))


@router.post("/diagnostic", response_model=DiagnosticDTO)
def run_diagnostic(
    payload: DiagnosticRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    capteurs: CapteurHybridService = Depends(get_capteur_service),
):
    """Diagnostic d'un espace de l'organisation à partir de ses dernières mesures réelles (lecture seule)."""
    espace = EspaceVertRepositoryImpl(db).get_pour_organisation(payload.espace_id, current_user.organisation_id)
    if espace is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Espace vert introuvable")
    aujourd_hui = datetime.now(settings.fuseau).date()
    restriction = restrictions_en_vigueur([espace.id], aujourd_hui, RestrictionSecheresseRepositoryImpl(db))
    evaluation = evaluer_espace(espace, restriction.get(espace.id),
                                regles_depuis_parametres(current_user.organisation.parametres), aujourd_hui)
    return diagnostiquer_espace(espace, capteurs, BilanHydriqueRepositoryImpl(db), evaluation)
