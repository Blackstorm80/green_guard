"""Import du patrimoine depuis un tableur : analyse (aperçu, rien n'est écrit) puis création des lignes valides.

L'analyse lit le fichier (domain/logic/import_espaces.py), écarte les noms déjà présents dans l'organisation et
géocode en une seule demande les lignes valides sans coordonnées. La validation rejoue l'analyse sur le même
fichier (le cache du géocodage évite un second appel), crée toutes les lignes valides dans UNE transaction (tout
ou rien) puis recalcule les zones une seule fois.
"""
import logging
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy.orm import Session

from application.use_cases.zones import recalculer_si_automatique
from domain.logic.import_espaces import (
    LigneImport,
    analyser_ligne,
    appliquer_geocodage,
    champs_espace,
    decoder,
    demande_geocodage,
    geocodage_indisponible,
    lire_tableau,
    marquer_doublons,
)
from domain.models import ESPACE_ACTIF, EspaceVert, User
from domain.ports.geocodage import GeocodageIndisponibleError, IGeocodageService

logger = logging.getLogger(__name__)

APERCU, VALIDATION = "apercu", "validation"
SOURCE_GEOCODAGE = "Géoplateforme de l'IGN (Base Adresse Nationale), Licence ouverte 2.0"


@dataclass
class RapportImport:
    mode: str
    encodage: str
    separateur: str
    colonnes: dict[str, str]
    colonnes_ignorees: list[str]
    lignes: list[LigneImport]
    geocodage_demandes: int = 0
    geocodage_indisponible: bool = False
    espaces_crees: dict[int, int] = field(default_factory=dict)     # numéro de ligne → id de l'espace créé


def analyser_import(db: Session, organisation_id: int, contenu: bytes, geocodeur: IGeocodageService,
                    aujourd_hui: date, mode: str = APERCU) -> RapportImport:
    """Lève ImportImpossible si le fichier est refusé en entier."""
    texte, encodage = decoder(contenu)
    tableau = lire_tableau(texte, encodage)
    lignes = [analyser_ligne(numero, cellules, aujourd_hui) for numero, cellules in tableau.lignes]
    noms = {nom for (nom,) in db.query(EspaceVert.nom).filter(EspaceVert.organisation_id == organisation_id,
                                                              ESPACE_ACTIF)}
    marquer_doublons(lignes, noms)
    rapport = RapportImport(mode=mode, encodage=tableau.encodage, separateur=tableau.separateur,
                            colonnes=tableau.colonnes, colonnes_ignorees=tableau.colonnes_ignorees, lignes=lignes)

    a_geocoder = [ligne for ligne in lignes if ligne.a_geocoder]
    if a_geocoder:
        rapport.geocodage_demandes = len(a_geocoder)
        try:
            resultats = geocodeur.geocoder([demande_geocodage(ligne) for ligne in a_geocoder])
        except GeocodageIndisponibleError as exc:
            logger.warning("Import du patrimoine (organisation %s) : géocodage indisponible (%s).",
                           organisation_id, exc)
            rapport.geocodage_indisponible = True
            for ligne in a_geocoder:
                geocodage_indisponible(ligne)
        else:
            for ligne in a_geocoder:
                appliquer_geocodage(ligne, resultats.get(str(ligne.numero)))
    return rapport


def creer_espaces(db: Session, user: User, rapport: RapportImport) -> list[EspaceVert]:
    """Crée les lignes valides en une transaction, puis recalcule les zones (une fois pour tout le lot)."""
    valides = [ligne for ligne in rapport.lignes if ligne.valide]
    if not valides:
        return []
    espaces = [EspaceVert(**champs_espace(ligne), organisation_id=user.organisation_id, cree_par=user.id)
               for ligne in valides]
    db.add_all(espaces)
    db.commit()
    rapport.espaces_crees = {ligne.numero: espace.id for ligne, espace in zip(valides, espaces, strict=True)}
    logger.info("Import du patrimoine (organisation %s) : %s espace(s) créé(s) par l'utilisateur %s.",
                user.organisation_id, len(espaces), user.id)
    recalculer_si_automatique(db, user.organisation_id, auteur_id=user.id)
    return espaces
