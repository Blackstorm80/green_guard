"""Priorités canicule (domain/logic/canicule.py) : épisode de chaleur prévu et espaces à servir en premier.

La chaleur est lue dans la prévision à 7 jours (température maximale de J à J+2), au point de chaque espace,
avec le même cache par point que la décision d'arrosage : aucun appel supplémentaire pour un espace déjà lu.
"""
from collections.abc import Mapping, Sequence
from datetime import date

from application.dto.canicule import EpisodeChaleurDTO, EspacePrioritaireCaniculeDTO
from application.use_cases.prevision import MeteoPrevue, lire_meteo_prevue, vigilances_canicule
from domain.logic.canicule import (
    METHODE,
    SEUIL_CANICULE_DEFAUT_C,
    VigilanceCanicule,
    episode_de_chaleur,
    est_sensible,
    libelle_sensibilite,
    texte_canicule,
)
from domain.ports.capteurs import EspaceIdentifie
from domain.ports.meteo import IMeteoService

AVERTISSEMENT_INDISPONIBLE = ("Prévision de chaleur indisponible (service météo) : les priorités canicule des espaces "
                              "fréquentés par un public sensible ne sont pas évaluées.")


def sensibilite_de(espace: EspaceIdentifie) -> str:
    return getattr(espace, "sensibilite", None) or "aucune"


def espaces_sensibles(espaces: Sequence[EspaceIdentifie]) -> list[EspaceIdentifie]:
    return [e for e in espaces if est_sensible(sensibilite_de(e))]


def canicule_des_espaces_sensibles(
    espaces: Sequence[EspaceIdentifie],
    meteo_service: IMeteoService,
    aujourd_hui: date,
    seuil_c: float = SEUIL_CANICULE_DEFAUT_C,
) -> tuple[dict[int, VigilanceCanicule], bool]:
    """Vigilance des seuls espaces sensibles (aucun appel sans espace sensible) et indisponibilité de la météo."""
    meteo: MeteoPrevue = lire_meteo_prevue(espaces_sensibles(espaces), meteo_service)
    return vigilances_canicule(meteo, aujourd_hui, seuil_c), meteo.indisponible


def episode_dto(
    espaces: Sequence[EspaceIdentifie],
    vigilances: Mapping[int, VigilanceCanicule],
    aujourd_hui: date,
    statuts: Mapping[int, str] | None = None,
) -> EpisodeChaleurDTO | None:
    """Épisode de chaleur prévu sur au moins un espace ; liste des espaces sensibles concernés (servis en premier),
    les plus chauds d'abord. None sans chaleur prévue au seuil."""
    par_id = {e.id: e for e in espaces}
    concernes = {i: v for i, v in vigilances.items() if i in par_id}
    episode = episode_de_chaleur(list(concernes.values()))
    if episode is None:
        return None
    prioritaires = [
        EspacePrioritaireCaniculeDTO(
            espace_id=i, nom=par_id[i].nom, ville=getattr(par_id[i], "ville", None),
            sensibilite=sensibilite_de(par_id[i]), sensibilite_libelle=libelle_sensibilite(sensibilite_de(par_id[i])),
            temperature_max_c=round(v.temperature_max_c, 1), jour_le_plus_chaud=v.jour_le_plus_chaud,
            statut_hydrique=(statuts or {}).get(i),
        )
        for i, v in concernes.items() if est_sensible(sensibilite_de(par_id[i]))
    ]
    prioritaires.sort(key=lambda p: (-p.temperature_max_c, p.nom.lower(), p.espace_id))
    texte = texte_canicule(episode, aujourd_hui)
    if prioritaires:
        texte += (f" {len(prioritaires)} espace(s) fréquenté(s) par un public sensible à arroser en priorité : "
                  + ", ".join(p.nom for p in prioritaires) + ".")
    else:
        texte += (" Aucun espace fréquenté par un public sensible n'est concerné (renseignez la sensibilité des "
                  "espaces proches d'écoles, de crèches ou d'EHPAD).")
    return EpisodeChaleurDTO(
        texte=texte, jour=episode.jour, temperature_max_c=round(episode.temperature_max_c, 1),
        jour_le_plus_chaud=episode.jour_le_plus_chaud, seuil_c=episode.seuil_c, espaces_concernes=len(concernes),
        espaces_prioritaires=prioritaires, methode=METHODE,
    )
