from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from api.deps.auth import exiger_role, get_current_user
from application.use_cases.zones import reconstruire_zones
from domain.logic.clustering import calculer_couleur_gauge
from domain.logic.droits import ROLES_GESTION
from domain.models import ESPACE_ACTIF, EspaceVert, User, ZoneIntelligente
from infrastructure.database import get_db
from schema.zones import ReconstructionZonesRead, ZoneIntelligenteRead

router = APIRouter()


def zones_lues(db: Session, organisation_id: int) -> list[ZoneIntelligenteRead]:
    zones = (
        db.query(ZoneIntelligente)
        .filter(ZoneIntelligente.organisation_id == organisation_id)
        .order_by(ZoneIntelligente.id)
        .all()
    )
    return [
        ZoneIntelligenteRead(
            id=z.id, nom=z.nom, sante_moyenne=z.sante_moyenne, nb_espaces=z.nb_espaces,
            centroid_lat=z.centroid_lat, centroid_lon=z.centroid_lon, rayon_km=z.rayon_km,
            granularite=z.granularite, couleur_gauge=calculer_couleur_gauge(z.sante_moyenne),
        )
        for z in zones
    ]


@router.post("/clustering/rebuild", response_model=ReconstructionZonesRead, status_code=status.HTTP_201_CREATED)
def rebuild_zones(
    current_user: User = Depends(exiger_role(*ROLES_GESTION)),
    db: Session = Depends(get_db),
):
    """Recalcule tout de suite les zones de l'organisation (réglages de `/organisations/moi/zones`).

    Le recalcul est par ailleurs automatique à chaque changement du patrimoine : cette route sert au bouton
    « Recalculer maintenant » des réglages."""
    actifs = db.query(EspaceVert.id).filter(EspaceVert.organisation_id == current_user.organisation_id,
                                            ESPACE_ACTIF).count()
    if not actifs:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Aucun espace vert à regrouper.")
    resultat = reconstruire_zones(db, organisation_id=current_user.organisation_id)
    zones = resultat.zones
    return {"message": f"{len(zones)} zone(s) intelligente(s) recalculée(s).", "zones": [z.nom for z in zones]}


@router.get("/", response_model=list[ZoneIntelligenteRead])
def lister_zones(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Zones intelligentes de l'organisation, prêtes à afficher."""
    return zones_lues(db, current_user.organisation_id)
