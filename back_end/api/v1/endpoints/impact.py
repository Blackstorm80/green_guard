"""Comptabilité de l'eau et rapport d'impact : synthèse sur une période et bulletin mensuel pour l'élu.

Lecture par tout membre de l'organisation (lecteur compris) : ce sont des documents de pilotage et de compte
rendu. Paramètres (prix du m³, référence, saison) : /organisations/moi/impact.

Un rapport sur trois ans lit tous les bilans de la période et calcule en mémoire : les lectures sont limitées
par utilisateur (LECTURES_PAR_MINUTE, 429 au-delà) pour qu'une boucle d'appels n'occupe pas le serveur.
"""
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from api.deps.auth import get_current_user
from api.deps.rate_limit import RateLimiter
from application.dto.impact import BulletinDTO, RapportImpactDTO
from application.use_cases.impact import bulletin_mensuel, rapport_impact
from config import settings
from domain.logic.impact import mois_precedent, parametres_impact
from domain.models import User
from infrastructure.database import get_db
from infrastructure.repositories.action_irrigation_repository_impl import ActionIrrigationRepositoryImpl
from infrastructure.repositories.bilan_hydrique_repository_impl import BilanHydriqueRepositoryImpl
from infrastructure.repositories.espace_vert_repository_impl import EspaceVertRepositoryImpl

router = APIRouter()
PERIODE_MAX_JOURS = 1096   # 3 ans
# Rapport et bulletin confondus : large pour un écran qui change de période, bloquant pour une boucle
LECTURES_PAR_MINUTE = 30
limiteur_impact = RateLimiter(max_requetes=LECTURES_PAR_MINUTE, fenetre_s=60)
# Bornes des dates (hors de ces bornes, les conversions de fuseau débordent)
JOUR_MIN, JOUR_MAX = date(2000, 1, 1), date(2100, 12, 31)
MOTIF_MOIS = r"^(20\d{2}|2100)-(0[1-9]|1[0-2])$"   # de 2000-01 à 2100-12


def _erreur(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail)


def _aujourd_hui() -> date:
    return datetime.now(settings.fuseau).date()


def _limiter(user: User) -> None:
    limiteur_impact.consommer(f"utilisateur:{user.id}:impact")


@router.get("/", response_model=RapportImpactDTO)
def lire_impact(
    du: date | None = Query(None, ge=JOUR_MIN, le=JOUR_MAX,
                            description="Premier jour (inclus) ; défaut : 1er janvier de l'année du jour « au »"),
    au: date | None = Query(None, ge=JOUR_MIN, le=JOUR_MAX,
                            description="Dernier jour (inclus) ; défaut et au plus : aujourd'hui"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Comptabilité de l'eau de l'organisation sur la période : besoin théorique, volumes recommandé, réel et de
    référence, économies (m³ et €), taux de couverture, rapports au besoin « à climat constant », énergie de
    rafraîchissement et carbone ; détail par espace. Chaque chiffre porte sa méthode et sa fiabilité.
    LECTURES_PAR_MINUTE lectures par utilisateur et par minute (rapport et bulletin confondus)."""
    _limiter(current_user)
    aujourd_hui = _aujourd_hui()
    au = min(au or aujourd_hui, aujourd_hui)   # aucun bilan ni arrosage dans le futur
    du = du or au.replace(month=1, day=1)
    if du > au:
        raise _erreur("La date de début doit précéder la date de fin (et ne pas être dans le futur).")
    if (au - du).days >= PERIODE_MAX_JOURS:
        raise _erreur("Période trop longue : 3 ans au plus.")
    return rapport_impact(
        EspaceVertRepositoryImpl(db).list_par_organisation(current_user.organisation_id),
        BilanHydriqueRepositoryImpl(db), ActionIrrigationRepositoryImpl(db), current_user.organisation_id,
        parametres_impact(current_user.organisation.parametres), du, au, settings.fuseau,
    )


@router.get("/bulletin", response_model=BulletinDTO)
def lire_bulletin(
    mois: str | None = Query(None, pattern=MOTIF_MOIS, examples=["2026-07"],
                             description="Mois AAAA-MM ; défaut : le mois précédent (dernier mois complet)"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Bulletin mensuel pour l'élu : eau consommée, eau économisée, euros économisés, espaces en bonne santé,
    phrases en langage clair et comparaison au mois précédent. Le mois en cours est arrêté à aujourd'hui."""
    _limiter(current_user)
    aujourd_hui = _aujourd_hui()
    if mois is None:
        premier = mois_precedent(aujourd_hui)
    else:
        try:
            premier = date(int(mois[:4]), int(mois[5:7]), 1)
        except ValueError:
            raise _erreur("Mois invalide (format AAAA-MM).") from None
        if not JOUR_MIN <= premier <= JOUR_MAX:
            raise _erreur("Mois hors bornes (de 2000-01 à 2100-12).")
        if premier > aujourd_hui:
            raise _erreur("Le bulletin d'un mois futur n'existe pas encore.")
    return bulletin_mensuel(
        EspaceVertRepositoryImpl(db).list_par_organisation(current_user.organisation_id),
        BilanHydriqueRepositoryImpl(db), ActionIrrigationRepositoryImpl(db), current_user.organisation_id,
        parametres_impact(current_user.organisation.parametres), premier, aujourd_hui, settings.fuseau,
    )
