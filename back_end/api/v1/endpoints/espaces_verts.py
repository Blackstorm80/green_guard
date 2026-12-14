from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from api.deps.auth import exiger_role, get_current_user
from api.v1.endpoints.meteo import ERREUR_METEO, get_meteo_service
from application.dto.conversion import SimulationConversionDTO
from application.dto.prevision import PrevisionDTO
from application.use_cases.archivage import (
    EspaceNonArchiveError,
    archiver_espace,
    restaurer_espace,
    supprimer_espace_definitivement,
)
from application.use_cases.bilans_hydriques import historique_des_bilans
from application.use_cases.conversion import simulation_conversion_espace
from application.use_cases.prevision import prevision_de_l_espace
from application.use_cases.secheresse import evaluer_espace, restrictions_en_vigueur
from application.use_cases.zones import recalculer_si_automatique
from config import settings
from domain import models
from domain.logic.canicule import seuil_canicule
from domain.logic.droits import ROLES_GESTION
from domain.logic.exploitation import SuppressionDefinitiveRefusee
from domain.logic.prevision import PrevisionImpossibleError, PrevisionMeteoIncompleteError
from domain.logic.secheresse import regles_depuis_parametres
from domain.ports.meteo import IMeteoService, MeteoIndisponibleError
from infrastructure.database import get_db
from infrastructure.repositories.bilan_hydrique_repository_impl import BilanHydriqueRepositoryImpl
from infrastructure.repositories.espace_vert_repository_impl import EspaceVertRepositoryImpl
from infrastructure.repositories.restriction_secheresse_repository_impl import RestrictionSecheresseRepositoryImpl
from schema.bilans_hydriques import BilanHydriqueRead
from schema.conversion import CouvertCible, SimulationConversionDemande
from schema.espaces_verts import EspaceVertCreate, EspaceVertRead, EspaceVertUpdate

router = APIRouter()
gestionnaire = exiger_role(*ROLES_GESTION)
# Champs qui servent au regroupement en zones : leur modification relance le recalcul automatique
CHAMPS_DES_ZONES = {"latitude", "longitude", "ville", "zone", "source_eau", "type_sol", "exposition",
                    "coefficient_cultural"}


def _zones_a_jour(db: Session, user: models.User, espace: models.EspaceVert | None = None):
    """Recalcul automatique des zones (jamais en échec) ; l'espace renvoyé porte sa nouvelle zone."""
    recalculer_si_automatique(db, user.organisation_id, auteur_id=user.id)
    if espace is not None:
        db.refresh(espace)
    return espace


def _espace_de_l_organisation(espace_id: int, db: Session, user: models.User,
                              inclure_archives: bool = False) -> models.EspaceVert:
    """404 aussi bien pour un espace inexistant que pour celui d'une autre organisation (pas de fuite d'existence).
    Un espace archivé répond 404 partout, sauf pour sa restauration et sa suppression définitive."""
    espace = EspaceVertRepositoryImpl(db).get_pour_organisation(espace_id, user.organisation_id,
                                                                inclure_archives=inclure_archives)
    if espace is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Espace vert introuvable")
    return espace


@router.get("/", response_model=list[EspaceVertRead])
def get_espaces_verts(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """Patrimoine actif de l'organisation de l'utilisateur connecté (espaces archivés exclus)."""
    return EspaceVertRepositoryImpl(db).list_par_organisation(current_user.organisation_id)


@router.get("/archives", response_model=list[EspaceVertRead])
def get_espaces_archives(db: Session = Depends(get_db), current_user: models.User = Depends(gestionnaire)):
    """Espaces archivés de l'organisation (gestionnaire, admin), du plus récemment archivé au plus ancien."""
    return EspaceVertRepositoryImpl(db).list_archives_par_organisation(current_user.organisation_id)


@router.post("/", response_model=EspaceVertRead, status_code=status.HTTP_201_CREATED)
def create_espace_vert(
    espace_data: EspaceVertCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(gestionnaire),
):
    """Crée un espace vert dans l'organisation de l'utilisateur connecté."""
    espace = models.EspaceVert(**espace_data.model_dump(exclude_none=True),
                               organisation_id=current_user.organisation_id, cree_par=current_user.id)
    return _zones_a_jour(db, current_user, EspaceVertRepositoryImpl(db).save(espace))


@router.get("/{espace_id}", response_model=EspaceVertRead)
def get_espace_vert(
    espace_id: int, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)
):
    return _espace_de_l_organisation(espace_id, db, current_user)


@router.get("/{espace_id}/bilans", response_model=list[BilanHydriqueRead])
def get_bilans_espace_vert(
    espace_id: int,
    jours: int = Query(30, ge=1, le=365, description="Profondeur de l'historique en jours (aujourd'hui compris)."),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Historique des bilans hydriques et de leurs termes, par date croissante."""
    espace = _espace_de_l_organisation(espace_id, db, current_user)
    aujourd_hui = datetime.now(settings.fuseau).date()
    return historique_des_bilans(espace.id, jours, aujourd_hui, BilanHydriqueRepositoryImpl(db))


@router.get("/{espace_id}/prevision", response_model=PrevisionDTO)
def get_prevision_espace_vert(
    espace_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
    meteo_service: IMeteoService = Depends(get_meteo_service),
):
    """Réserve projetée de J à J+7, dates de bascule et décision (arroser, reporter, surveiller, rien,
    ou interdit sous restriction sécheresse), température maximale prévue et vigilance canicule (J..J+2)."""
    espace = _espace_de_l_organisation(espace_id, db, current_user)
    aujourd_hui = datetime.now(settings.fuseau).date()
    restriction = restrictions_en_vigueur([espace.id], aujourd_hui, RestrictionSecheresseRepositoryImpl(db))
    evaluation = evaluer_espace(espace, restriction.get(espace.id),
                                regles_depuis_parametres(current_user.organisation.parametres), aujourd_hui)
    try:
        return prevision_de_l_espace(espace, BilanHydriqueRepositoryImpl(db), meteo_service, settings.fuseau,
                                     evaluation=evaluation,
                                     seuil_canicule_c=seuil_canicule(current_user.organisation.parametres))
    except (MeteoIndisponibleError, PrevisionMeteoIncompleteError):
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=ERREUR_METEO) from None
    except PrevisionImpossibleError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Prévision indisponible : aucun bilan hydrique récent pour cet espace (calculé à chaque heure).",
        ) from None


def _simulation(espace_id: int, couvert_cible: str, db: Session, user: models.User) -> SimulationConversionDTO:
    espace = _espace_de_l_organisation(espace_id, db, user)
    return simulation_conversion_espace(espace, couvert_cible, BilanHydriqueRepositoryImpl(db),
                                        user.organisation.parametres, datetime.now(settings.fuseau).date())


@router.post("/{espace_id}/simulation-conversion", response_model=SimulationConversionDTO)
def simuler_conversion_espace_vert(
    espace_id: int,
    demande: SimulationConversionDemande,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(gestionnaire),
):
    """Simulateur de conversion (gestionnaire, admin) : besoin en eau annuel actuel et après conversion vers un
    couvert plus sobre (gazon, prairie à fauche tardive, massif sec, arbustes sur paillage), m³ et € économisés
    par an. Calcul seul : rien n'est enregistré ni modifié."""
    return _simulation(espace_id, demande.couvert_cible, db, current_user)


@router.get("/{espace_id}/simulation-conversion", response_model=SimulationConversionDTO)
def lire_simulation_conversion_espace_vert(
    espace_id: int,
    couvert_cible: CouvertCible = Query(..., description="Couvert après conversion."),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Même simulation en lecture, pour tout membre (élu compris)."""
    return _simulation(espace_id, couvert_cible, db, current_user)


@router.put("/{espace_id}", response_model=EspaceVertRead)
def update_espace_vert(
    espace_id: int,
    espace_data: EspaceVertUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(gestionnaire),
):
    """Mise à jour partielle : seuls les champs envoyés sont modifiés."""
    espace = _espace_de_l_organisation(espace_id, db, current_user)
    champs = espace_data.model_dump(exclude_unset=True)
    modifies = {cle for cle, valeur in champs.items() if getattr(espace, cle) != valeur}
    for key, value in champs.items():
        setattr(espace, key, value)
    if modifies & {"latitude", "longitude"}:
        espace.geocodage_score = None       # position corrigée à la main : ce n'est plus celle du géocodage
    espace = EspaceVertRepositoryImpl(db).save(espace)
    return _zones_a_jour(db, current_user, espace) if modifies & CHAMPS_DES_ZONES else espace


@router.delete("/{espace_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_espace_vert(
    espace_id: int,
    definitif: bool = Query(False, description="Suppression définitive (admin, espace déjà archivé) au lieu de "
                                               "l'archivage."),
    confirmation: str | None = Query(None, max_length=200,
                                     description="Suppression définitive : nom exact de l'espace."),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(gestionnaire),
):
    """Archive l'espace (gestionnaire, admin) : il sort des listes et des calculs, son historique est conservé.

    `definitif=true` : suppression définitive de l'espace et de tout son historique (mesures, bilans, arrosages,
    registre sécheresse), réservée à l'administrateur, sur un espace déjà archivé, confirmée par son nom exact.
    """
    repo = EspaceVertRepositoryImpl(db)
    if not definitif:
        archiver_espace(_espace_de_l_organisation(espace_id, db, current_user), repo)
        _zones_a_jour(db, current_user)
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    espace = _espace_de_l_organisation(espace_id, db, current_user, inclure_archives=True)
    try:
        supprimer_espace_definitivement(espace, current_user.role, confirmation, repo)
    except SuppressionDefinitiveRefusee as exc:
        raise HTTPException(status_code=exc.code_http, detail=str(exc)) from None
    _zones_a_jour(db, current_user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{espace_id}/restaurer", response_model=EspaceVertRead)
def restaurer_espace_vert(
    espace_id: int, db: Session = Depends(get_db), current_user: models.User = Depends(gestionnaire)
):
    """Restaure un espace archivé (gestionnaire, admin) : il revient dans les listes et les calculs ; le worker
    rattrape ses bilans manquants (92 jours au plus) à son passage suivant."""
    espace = _espace_de_l_organisation(espace_id, db, current_user, inclure_archives=True)
    try:
        espace = restaurer_espace(espace, EspaceVertRepositoryImpl(db))
    except EspaceNonArchiveError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from None
    return _zones_a_jour(db, current_user, espace)
