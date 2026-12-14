"""Tournée d'arrosage du jour (technicien, gestionnaire, admin) et arrêt « fait » : un arrosage réalisé avec son
volume, enregistré comme toute intervention (contrôle sécheresse, apport compté dans le bilan, registre)."""
from dataclasses import replace
from datetime import datetime

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from api.deps.auth import exiger_role
from api.v1.endpoints.capteurs import get_capteur_service
from api.v1.endpoints.interventions import enregistrer_nouvelle_intervention
from api.v1.endpoints.meteo import get_meteo_service
from api.v1.endpoints.secheresse import get_vigieau_service
from application.dto.tournees import TourneeDTO
from application.use_cases.generer_bilans_hydriques_journaliers import bornes_du_jour
from application.use_cases.secheresse import restrictions_en_vigueur
from application.use_cases.tournees import tournee_du_jour
from config import settings
from domain.logic.canicule import seuil_canicule
from domain.logic.droits import ROLES_INTERVENTION
from domain.logic.prevision import formater_jour
from domain.logic.secheresse import regles_depuis_parametres
from domain.logic.tournees import CAPACITE_CITERNE_MAX_L, parametres_tournee
from domain.models import User
from domain.ports.meteo import IMeteoService
from domain.ports.vigieau import IVigieauService
from infrastructure.database import get_db
from infrastructure.repositories.espace_vert_repository_impl import EspaceVertRepositoryImpl
from infrastructure.repositories.intervention_repository_impl import InterventionRepositoryImpl
from infrastructure.repositories.restriction_secheresse_repository_impl import RestrictionSecheresseRepositoryImpl
from infrastructure.services.capteur_hybrid_service import CapteurHybridService
from schema.interventions import VOLUME_MAX_L, InterventionCreate, InterventionRead

router = APIRouter()
intervenant = exiger_role(*ROLES_INTERVENTION)


class ArretFait(BaseModel):
    """Volume réellement versé (pré-rempli avec la dose de l'arrêt) ; heure réelle de l'arrosage si saisie après."""
    volume_eau_l: float = Field(..., gt=0, le=VOLUME_MAX_L)
    realisee_le: datetime | None = None
    description: str | None = Field(None, max_length=500)


@router.get("/aujourdhui", response_model=TourneeDTO)
def lire_tournee_du_jour(
    capacite_citerne_l: float | None = Query(
        None, gt=0, le=CAPACITE_CITERNE_MAX_L,
        description="Capacité de la tonne à eau (L) ; défaut : paramètre capacite_citerne_l de l'organisation."),
    current_user: User = Depends(intervenant),
    db: Session = Depends(get_db),
    capteurs: CapteurHybridService = Depends(get_capteur_service),
    meteo: IMeteoService = Depends(get_meteo_service),
):
    """Espaces à arroser aujourd'hui, avec leur dose en litres, répartis en rotations de citerne et ordonnés par
    plus proche voisin depuis le dépôt (organisations.parametres depot_lat, depot_lon). En vigilance canicule,
    les espaces fréquentés par un public sensible passent en tête (organisations.parametres seuil_canicule_c)."""
    aujourd_hui = datetime.now(settings.fuseau).date()
    organisation_id = current_user.organisation_id
    espaces = EspaceVertRepositoryImpl(db).list_resume_par_organisation(organisation_id)
    parametres = parametres_tournee(current_user.organisation.parametres)
    if capacite_citerne_l is not None:
        parametres = replace(parametres, capacite_citerne_l=capacite_citerne_l)
    restrictions = restrictions_en_vigueur([e.id for e in espaces], aujourd_hui,
                                           RestrictionSecheresseRepositoryImpl(db))
    debut, fin = bornes_du_jour(aujourd_hui, settings.fuseau)
    return tournee_du_jour(
        espaces=espaces, capteur_service=capteurs, meteo_service=meteo,
        regles=regles_depuis_parametres(current_user.organisation.parametres), restrictions=restrictions,
        parametres=parametres,
        arrosages_du_jour=InterventionRepositoryImpl(db).arrosages_realises(organisation_id, debut, fin),
        fuseau=settings.fuseau, seuil_canicule_c=seuil_canicule(current_user.organisation.parametres),
    )


@router.post("/aujourdhui/arrets/{espace_id}/fait", response_model=InterventionRead,
             status_code=status.HTTP_201_CREATED)
def marquer_arret_fait(
    espace_id: int,
    data: ArretFait,
    current_user: User = Depends(intervenant),
    db: Session = Depends(get_db),
    meteo: IMeteoService = Depends(get_meteo_service),
    vigieau: IVigieauService = Depends(get_vigieau_service),
):
    """Crée l'intervention d'arrosage terminée avec le volume versé. Mêmes contrôles qu'une intervention :
    404 hors organisation, 409 si l'arrosage est interdit (motif), 422 surface inconnue ou date invalide."""
    description = data.description or f"Tournée d'arrosage du {formater_jour(datetime.now(settings.fuseau).date())}"
    intervention = InterventionCreate(espace_id=espace_id, type="arrosage", statut="terminee",
                                      volume_eau_l=data.volume_eau_l, realisee_le=data.realisee_le,
                                      description=description)
    return enregistrer_nouvelle_intervention(db, intervention, current_user, meteo, vigieau)
