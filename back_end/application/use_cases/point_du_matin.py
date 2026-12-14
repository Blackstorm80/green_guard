"""Point du matin (domain/logic/point_du_matin.py) : contenu d'une organisation et envoi à ses membres abonnés.

Le contenu reprend les calculs déjà exposés par l'API, sans en inventer : la tournée du jour (espaces à arroser
aujourd'hui ou demain, arrosages interdits) et l'état sécheresse (niveau VigiEau par espace). Il est calculé une
fois par organisation, puis chaque abonné reçoit son propre lien de désabonnement.
"""
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from application.dto.secheresse import EtatSecheresseDTO
from application.dto.tournees import TourneeDTO
from domain.logic.point_du_matin import ArretDuMatin, EspaceInterdit, PointDuMatin, rediger_point_du_matin
from domain.logic.tournees import A_FAIRE_PLUS_TARD, CRITIQUE_AUJOURD_HUI
from domain.ports.courriel import ICourrielService

logger = logging.getLogger(__name__)

# Avertissements de la tournée propres à l'organisation du camion (dépôt, citerne) : sans objet dans l'e-mail
MOTS_AVERTISSEMENTS_IGNORES = ("dépôt", "citerne")


@dataclass(frozen=True)
class Abonne:
    user_id: int
    email: str


def point_de_l_organisation(organisation: str, tournee: TourneeDTO, etat: EtatSecheresseDTO) -> PointDuMatin:
    arrets = sorted((a for r in tournee.rotations for a in r.arrets), key=lambda a: a.ordre)
    aujourd_hui = [a for a in arrets if a.criticite != A_FAIRE_PLUS_TARD]
    # Les arrêts critiques d'abord, puis l'ordre de priorité de la tournée
    aujourd_hui.sort(key=lambda a: (a.criticite != CRITIQUE_AUJOURD_HUI, a.ordre))
    synthese = etat.synthese
    return PointDuMatin(
        jour=tournee.date,
        organisation=organisation,
        a_arroser=[ArretDuMatin(nom=a.nom, critique=a.criticite == CRITIQUE_AUJOURD_HUI, litres=a.litres,
                                plage_interdite=a.plage_interdite) for a in aujourd_hui],
        a_arroser_demain=sum(1 for a in arrets if a.criticite == A_FAIRE_PLUS_TARD),
        interdits=[EspaceInterdit(nom=e.nom, motif=e.motif) for e in tournee.exclus],
        niveau_secheresse_max=synthese.niveau_max,
        espaces_interdits_secheresse=synthese.espaces_interdits,
        espaces_avec_plage=synthese.espaces_avec_plage,
        espaces_niveau_inconnu=synthese.espaces_niveau_inconnu,
        avertissements=[a for a in tournee.avertissements
                        if not any(mot in a for mot in MOTS_AVERTISSEMENTS_IGNORES)],
    )


def envoyer_point_du_matin(
    point: PointDuMatin,
    abonnes: Sequence[Abonne],
    courriel_service: ICourrielService,
    lien_application: str,
    lien_desabonnement: Callable[[int], str],
) -> list[int]:
    """Envoie le point à chaque abonné ; renvoie les comptes servis (un échec n'arrête pas les envois suivants)."""
    servis = []
    for abonne in abonnes:
        lien = lien_desabonnement(abonne.user_id)
        courriel = rediger_point_du_matin(point, lien_application, lien)
        if courriel_service.envoyer(abonne.email, courriel.sujet, courriel.texte, courriel.html,
                                    {"List-Unsubscribe": f"<{lien}>"}):
            servis.append(abonne.user_id)
    return servis
