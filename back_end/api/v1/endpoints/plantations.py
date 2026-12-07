"""Plantations sous garantie de reprise : par espace (CRUD) et pour toute l'organisation (liste, taux de reprise).

`router` est monté sous /espaces-verts, `router_organisation` sous /plantations (main.py).
"""
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from api.deps.auth import exiger_role, get_current_user
from api.v1.endpoints.espaces_verts import _espace_de_l_organisation
from application.dto.plantations import TauxReprisesDTO
from application.use_cases.plantations import (
    ModificationNonAutoriseeError,
    PlantationInvalideError,
    creer_plantation,
    modifier_plantation,
    supprimer_plantation,
    taux_de_reprise_organisation,
)
from domain.logic.droits import ROLES_GESTION, ROLES_INTERVENTION
from domain.models import Plantation, User
from infrastructure.database import get_db
from infrastructure.repositories.plantation_repository_impl import PlantationRepositoryImpl
from schema.plantations import (
    PlantationCreate,
    PlantationOrganisationRead,
    PlantationRead,
    PlantationUpdate,
    StatutPlantation,
)

router = APIRouter()
router_organisation = APIRouter()
gestionnaire = exiger_role(*ROLES_GESTION)
intervenant = exiger_role(*ROLES_INTERVENTION)


def _plantation(espace_id: int, plantation_id: int, db: Session, user: User) -> Plantation:
    """404 pour un espace ou une plantation d'une autre organisation, comme pour un objet inexistant."""
    espace = _espace_de_l_organisation(espace_id, db, user)
    plantation = PlantationRepositoryImpl(db).get_pour_espace(plantation_id, espace.id)
    if plantation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plantation introuvable")
    return plantation


@router.get("/{espace_id}/plantations", response_model=list[PlantationRead])
def lister_plantations(espace_id: int, db: Session = Depends(get_db),
                       current_user: User = Depends(get_current_user)):
    """Plantations de l'espace, de la plus récente à la plus ancienne."""
    espace = _espace_de_l_organisation(espace_id, db, current_user)
    return PlantationRepositoryImpl(db).lister_par_espace(espace.id)


@router.post("/{espace_id}/plantations", response_model=PlantationRead, status_code=status.HTTP_201_CREATED)
def ajouter_plantation(espace_id: int, data: PlantationCreate, db: Session = Depends(get_db),
                       current_user: User = Depends(gestionnaire)):
    """Fin de garantie absente : un an après la plantation."""
    espace = _espace_de_l_organisation(espace_id, db, current_user)
    return creer_plantation(PlantationRepositoryImpl(db), espace, data.model_dump(), current_user.id)


@router.get("/{espace_id}/plantations/{plantation_id}", response_model=PlantationRead)
def lire_plantation(espace_id: int, plantation_id: int, db: Session = Depends(get_db),
                    current_user: User = Depends(get_current_user)):
    return _plantation(espace_id, plantation_id, db, current_user)


@router.put("/{espace_id}/plantations/{plantation_id}", response_model=PlantationRead)
def maj_plantation(espace_id: int, plantation_id: int, data: PlantationUpdate, db: Session = Depends(get_db),
                   current_user: User = Depends(intervenant)):
    """Mise à jour partielle. Le technicien ne peut changer que le statut (403 sinon)."""
    plantation = _plantation(espace_id, plantation_id, db, current_user)
    try:
        return modifier_plantation(PlantationRepositoryImpl(db), plantation, data.model_dump(exclude_unset=True),
                                   current_user.role)
    except ModificationNonAutoriseeError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from None
    except PlantationInvalideError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from None


@router.delete("/{espace_id}/plantations/{plantation_id}", status_code=status.HTTP_204_NO_CONTENT)
def retirer_plantation(espace_id: int, plantation_id: int, db: Session = Depends(get_db),
                       current_user: User = Depends(gestionnaire)):
    supprimer_plantation(PlantationRepositoryImpl(db), _plantation(espace_id, plantation_id, db, current_user))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router_organisation.get("/", response_model=list[PlantationOrganisationRead])
def lister_plantations_organisation(
    statut: StatutPlantation | None = Query(None, description="Filtrer sur un statut"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Toutes les plantations de l'organisation, de la plus récente à la plus ancienne."""
    return PlantationRepositoryImpl(db).lister_par_organisation(current_user.organisation_id, statut)


@router_organisation.get("/taux-reprise", response_model=TauxReprisesDTO)
def lire_taux_de_reprise(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Taux de reprise par année de plantation et toutes années confondues (pondéré par le nombre de végétaux)."""
    return taux_de_reprise_organisation(PlantationRepositoryImpl(db), current_user.organisation_id)
