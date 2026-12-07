"""Import du patrimoine depuis un tableur CSV (gestionnaire, admin) : modèle, aperçu puis validation."""
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from api.deps.auth import exiger_role
from api.deps.rate_limit import RateLimiter
from application.use_cases.import_espaces import (
    SOURCE_GEOCODAGE,
    VALIDATION,
    RapportImport,
    analyser_import,
    creer_espaces,
)
from config import settings
from domain import models
from domain.logic.droits import ROLES_GESTION
from domain.logic.import_espaces import (
    GEOCODAGE,
    NOMS_SEPARATEURS,
    TAILLE_MAX_OCTETS,
    ImportImpossible,
    modele_csv,
)
from domain.ports.geocodage import IGeocodageService
from infrastructure.database import get_db
from infrastructure.services.geocodage import GeocodageGeoplateforme
from schema.import_espaces import GeocodageImportRead, LigneImportRead, RapportImportRead, ResumeImportRead

router = APIRouter()
gestionnaire = exiger_role(*ROLES_GESTION)
# Chaque analyse peut interroger le géocodage de l'IGN : 20 analyses par organisation et par tranche de 10 minutes
limiteur_import = RateLimiter(max_requetes=20, fenetre_s=600)
BOM = "﻿"


def get_geocodage_service() -> IGeocodageService:
    return GeocodageGeoplateforme()


def _rapport_lu(rapport: RapportImport) -> RapportImportRead:
    lignes = []
    for ligne in rapport.lignes:
        v = ligne.valeurs
        lignes.append(LigneImportRead(
            numero=ligne.numero, statut="valide" if ligne.valide else "erreur",
            nom=v.get("nom"), adresse=v.get("adresse"), code_postal=v.get("code_postal"), commune=v.get("commune"),
            secteur=v.get("secteur"), latitude=v.get("latitude"), longitude=v.get("longitude"),
            origine_position=ligne.origine_position, geocodage_score=ligne.geocodage_score,
            geocodage_libelle=ligne.geocodage_libelle, surface_m2=v.get("surface_m2"),
            type_espace=v.get("type_espace"), type_sol=v.get("type_sol"),
            profondeur_racinaire=v.get("profondeur_racinaire"), source_eau=v.get("source_eau"),
            sensibilite=v.get("sensibilite"), date_plantation=v.get("date_plantation"),
            erreurs=ligne.erreurs, avertissements=ligne.avertissements,
            espace_id=rapport.espaces_crees.get(ligne.numero),
        ))
    valides = sum(1 for ligne in rapport.lignes if ligne.valide)
    return RapportImportRead(
        mode=rapport.mode, encodage=rapport.encodage, separateur=NOMS_SEPARATEURS[rapport.separateur],
        colonnes_reconnues=rapport.colonnes, colonnes_ignorees=rapport.colonnes_ignorees,
        geocodage=GeocodageImportRead(
            demandes=rapport.geocodage_demandes, indisponible=rapport.geocodage_indisponible,
            trouves=sum(1 for ligne in rapport.lignes if ligne.origine_position == GEOCODAGE),
            source=SOURCE_GEOCODAGE),
        resume=ResumeImportRead(
            total=len(rapport.lignes), valides=valides, avec_erreur=len(rapport.lignes) - valides,
            avec_avertissement=sum(1 for ligne in rapport.lignes if ligne.avertissements),
            crees=len(rapport.espaces_crees)),
        lignes=lignes,
    )


@router.get("/import/modele.csv", response_class=Response,
            responses={200: {"content": {"text/csv": {}}, "description": "Modèle CSV (UTF-8, « ; »)"}})
def telecharger_modele_import(current_user: models.User = Depends(gestionnaire)):
    """Modèle de fichier : colonnes reconnues et deux exemples (UTF-8 avec BOM, séparateur « ; », pour Excel)."""
    return Response(content=BOM + modele_csv(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="modele_import_espaces.csv"'})


@router.post("/import", response_model=RapportImportRead)
def importer_patrimoine(
    mode: Literal["apercu", "validation"] = Query("apercu", description="apercu : rien n'est écrit ; validation : "
                                                  "création des lignes valides"),
    fichier: UploadFile = File(..., description="Fichier CSV (UTF-8 ou Windows-1252, « ; », « , » ou tabulation), "
                                                "2 Mo et 2 000 lignes au plus"),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(gestionnaire),
    geocodeur: IGeocodageService = Depends(get_geocodage_service),
):
    """Analyse un fichier d'espaces verts, ligne par ligne : valeurs normalisées, position (fichier ou géocodage de
    l'adresse, avec score de confiance), erreurs (ligne non importée) et avertissements (à vérifier).

    `mode=validation` crée en une transaction toutes les lignes valides, puis recalcule les zones. 413 au-delà de
    2 Mo ; 422 pour un fichier refusé en entier (illisible, classeur Excel, sans colonne « nom », plus de 2 000
    lignes) ; 429 au-delà de 20 analyses par organisation et par 10 minutes."""
    limiteur_import.consommer(f"organisation:{current_user.organisation_id}:import")
    # Lecture bornée en mémoire ; le nom et le chemin du fichier envoyé ne sont jamais utilisés
    contenu = fichier.file.read(TAILLE_MAX_OCTETS + 1)
    try:
        rapport = analyser_import(db, current_user.organisation_id, contenu, geocodeur,
                                  datetime.now(settings.fuseau).date(), mode=mode)
    except ImportImpossible as exc:
        code = status.HTTP_413_CONTENT_TOO_LARGE if exc.trop_volumineux else status.HTTP_422_UNPROCESSABLE_CONTENT
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    if mode == VALIDATION:
        creer_espaces(db, current_user, rapport)
    return _rapport_lu(rapport)
