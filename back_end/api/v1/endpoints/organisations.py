"""Organisation de l'utilisateur connecté, ses membres, et création d'organisations (superadmin)."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.deps.auth import exiger_role, exiger_superadmin, get_current_user, get_password_hash
from api.v1.endpoints.zones import zones_lues
from application.use_cases.organisations import (
    EmailDejaUtiliseError,
    MembreIntrouvableError,
    SlugDejaUtiliseError,
    creer_organisation_avec_admin,
    definir_parametres_impact,
    definir_reglages_zones,
    definir_regles_secheresse,
    mettre_a_jour_organisation,
    modifier_membre,
)
from application.use_cases.zones import recalculer_si_automatique
from domain.logic.droits import ADMIN, ROLES_ADMINISTRATION, ROLES_GESTION, DernierAdministrateurError
from domain.logic.impact import CLE_PARAMETRES as CLE_IMPACT
from domain.logic.impact import NOTE_PRIX, parametres_en_dict, parametres_impact
from domain.logic.secheresse import CLE_PARAMETRES, SOURCE_REGLES, parametres_depuis_regles, regles_depuis_parametres
from domain.logic.zones import CLE_PARAMETRES as CLE_ZONES
from domain.logic.zones import reglages_en_dict, reglages_zones
from domain.models import Organisation, User
from infrastructure.database import get_db
from infrastructure.repositories.organisation_repository_impl import OrganisationRepositoryImpl
from infrastructure.rls import contournement_rls
from schema.impact import ParametresImpactRead, ParametresImpactSchema
from schema.organisations import MembreRead, MembreUpdate, OrganisationCreate, OrganisationRead, OrganisationUpdate
from schema.secheresse import ReglesSecheresseRead, ReglesSecheresseSchema
from schema.zones import ReglagesZonesRead, ReglagesZonesSchema

router = APIRouter()


@router.get("/moi", response_model=OrganisationRead)
def lire_mon_organisation(current_user: User = Depends(get_current_user)):
    return current_user.organisation


@router.put("/moi", response_model=OrganisationRead)
def modifier_mon_organisation(
    data: OrganisationUpdate,
    current_user: User = Depends(exiger_role(*ROLES_GESTION)),
    db: Session = Depends(get_db),
):
    """Paramètres métier : gestionnaire ou administrateur. Nom de l'organisation : administrateur seul."""
    champs = data.model_dump(exclude_unset=True)
    if "nom" in champs and current_user.role != ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permissions insuffisantes")
    return mettre_a_jour_organisation(OrganisationRepositoryImpl(db), current_user.organisation, champs)


def _regles_lues(organisation: Organisation) -> dict:
    parametres = organisation.parametres or {}
    return {**parametres_depuis_regles(regles_depuis_parametres(parametres)),
            "personnalisees": bool(parametres.get(CLE_PARAMETRES)), "source": SOURCE_REGLES}


@router.get("/moi/secheresse", response_model=ReglesSecheresseRead)
def lire_regles_secheresse(current_user: User = Depends(get_current_user)):
    """Règles d'arrosage par niveau VigiEau et dérogations (défauts du guide national 2023 si non personnalisées).
    Lisibles par tout membre : elles expliquent les refus d'arrosage."""
    return _regles_lues(current_user.organisation)


@router.put("/moi/secheresse", response_model=ReglesSecheresseRead)
def modifier_regles_secheresse(
    data: ReglesSecheresseSchema,
    current_user: User = Depends(exiger_role(*ROLES_ADMINISTRATION)),
    db: Session = Depends(get_db),
):
    """Administrateur : règles adaptées à l'arrêté-cadre du département."""
    organisation = definir_regles_secheresse(OrganisationRepositoryImpl(db), current_user.organisation,
                                             data.model_dump())
    return _regles_lues(organisation)


def _parametres_impact_lus(organisation: Organisation) -> dict:
    parametres = organisation.parametres or {}
    return {**parametres_en_dict(parametres_impact(parametres)), "personnalises": bool(parametres.get(CLE_IMPACT)),
            "note_prix": NOTE_PRIX}


@router.get("/moi/impact", response_model=ParametresImpactRead)
def lire_parametres_impact(current_user: User = Depends(get_current_user)):
    """Prix du m³, pratique d'arrosage de référence et saison du rapport d'impact (défauts si non renseignés).
    Lisibles par tout membre : ils expliquent les chiffres du rapport et du bulletin."""
    return _parametres_impact_lus(current_user.organisation)


@router.put("/moi/impact", response_model=ParametresImpactRead)
def modifier_parametres_impact(
    data: ParametresImpactSchema,
    current_user: User = Depends(exiger_role(*ROLES_GESTION)),
    db: Session = Depends(get_db),
):
    """Gestionnaire ou administrateur. Remplace tous les paramètres de l'impact : un champ omis reprend sa
    valeur par défaut (référence omise ou null : non renseignée)."""
    organisation = definir_parametres_impact(OrganisationRepositoryImpl(db), current_user.organisation,
                                             data.model_dump(exclude_unset=True))
    return _parametres_impact_lus(organisation)


def _reglages_zones_lus(db: Session, organisation: Organisation) -> dict:
    parametres = organisation.parametres or {}
    return {**reglages_en_dict(reglages_zones(parametres)), "personnalises": bool(parametres.get(CLE_ZONES)),
            "zones": zones_lues(db, organisation.id)}


@router.get("/moi/zones", response_model=ReglagesZonesRead)
def lire_reglages_zones(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Réglages du regroupement en zones intelligentes et découpage en vigueur (tout membre)."""
    return _reglages_zones_lus(db, current_user.organisation)


@router.put("/moi/zones", response_model=ReglagesZonesRead)
def modifier_reglages_zones(
    data: ReglagesZonesSchema,
    current_user: User = Depends(exiger_role(*ROLES_GESTION)),
    db: Session = Depends(get_db),
):
    """Gestionnaire ou administrateur : remplace les réglages puis recalcule aussitôt les zones (même si le recalcul
    automatique est désactivé : les nouveaux réglages s'appliquent tout de suite)."""
    organisation = definir_reglages_zones(OrganisationRepositoryImpl(db), current_user.organisation,
                                          data.model_dump())
    recalculer_si_automatique(db, organisation.id, auteur_id=current_user.id, forcer=True)
    db.refresh(organisation)
    return _reglages_zones_lus(db, organisation)


@router.get("/moi/membres", response_model=list[MembreRead])
def lister_membres(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return OrganisationRepositoryImpl(db).lister_membres(current_user.organisation_id)


@router.put("/moi/membres/{membre_id}", response_model=MembreRead)
def modifier_un_membre(
    membre_id: int,
    data: MembreUpdate,
    current_user: User = Depends(exiger_role(*ROLES_ADMINISTRATION)),
    db: Session = Depends(get_db),
):
    """Change le rôle ou désactive un membre. L'organisation garde toujours un administrateur actif."""
    try:
        return modifier_membre(OrganisationRepositoryImpl(db), current_user.organisation_id, membre_id,
                               role=data.role, actif=data.is_active)
    except MembreIntrouvableError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Membre introuvable") from None
    except DernierAdministrateurError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from None


@router.post("/", response_model=OrganisationRead, status_code=status.HTTP_201_CREATED)
def creer_organisation(
    data: OrganisationCreate,
    _: User = Depends(exiger_superadmin),
    db: Session = Depends(get_db),
):
    """Administrateur de la plateforme : crée une organisation et son premier administrateur."""
    # Opération hors du périmètre de l'organisation du superadmin ; la réponse est construite avant
    # la fin du contournement, la nouvelle organisation n'étant pas lisible depuis son contexte.
    with contournement_rls(db):
        try:
            organisation = creer_organisation_avec_admin(
                OrganisationRepositoryImpl(db), nom=data.nom, slug=data.slug, admin_name=data.admin.name,
                admin_email=data.admin.email, mot_de_passe_hache=get_password_hash(data.admin.password),
            )
        except SlugDejaUtiliseError:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Identifiant déjà utilisé.") from None
        except (EmailDejaUtiliseError, IntegrityError):
            db.rollback()
            raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                                detail="Impossible de créer l'administrateur.") from None
        return OrganisationRead.model_validate(organisation)
