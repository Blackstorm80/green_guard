"""Tournée d'arrosage du jour : priorités, rotations de la tonne à eau, ordre de passage. Calculs purs.

1. Priorité des arrêts : priorité sécheresse de l'eau (jeunes plantations, arbres, massifs, puis le reste),
   puis criticité (critique aujourd'hui, arrosage à faire aujourd'hui, puis demain), puis réserve la plus basse.
2. Rotations : avec une capacité de citerne, les arrêts remplissent la citerne dans l'ordre de priorité ; un
   arrêt qui ne tient plus ouvre la rotation suivante (retour au dépôt pour refaire le plein). La première
   rotation sert donc toujours les arrêts les plus prioritaires. Sans capacité : une seule rotation.
3. Ordre de passage dans une rotation : plus proche voisin depuis le départ (le dépôt, sinon l'arrêt le plus
   prioritaire de la rotation). Heuristique simple, souvent 15 à 25 % plus longue que le circuit optimal :
   suffisante pour quelques dizaines d'arrêts, sans solveur.
Distances à vol d'oiseau (haversine) : indicatives, la voirie allonge le trajet réel.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

RAYON_TERRE_KM = 6371.0088
# Bornes des paramètres de l'organisation (organisations.parametres)
CLE_DEPOT_LAT, CLE_DEPOT_LON, CLE_CAPACITE = "depot_lat", "depot_lon", "capacite_citerne_l"
CAPACITE_CITERNE_MAX_L = 100_000

# Criticité d'un arrêt (plus petit = plus urgent)
CRITIQUE_AUJOURD_HUI, A_FAIRE_AUJOURD_HUI, A_FAIRE_PLUS_TARD = 0, 1, 2
LIBELLES_CRITICITE = {
    CRITIQUE_AUJOURD_HUI: "Critique aujourd'hui",
    A_FAIRE_AUJOURD_HUI: "À arroser aujourd'hui",
    A_FAIRE_PLUS_TARD: "À arroser demain au plus tard",
}


@dataclass(frozen=True)
class Point:
    latitude: float
    longitude: float


@dataclass(frozen=True)
class ArretCandidat:
    espace_id: int
    latitude: float
    longitude: float
    litres: float | None          # dose du jour ; None : surface inconnue
    priorite: int                 # priorité sécheresse (1 jeunes plantations … 4 gazons et autres)
    criticite: int
    reserve_percent: float | None = None

    @property
    def point(self) -> Point:
        return Point(self.latitude, self.longitude)


@dataclass(frozen=True)
class ArretPlanifie:
    arret: ArretCandidat
    ordre: int                            # rang de passage dans toute la tournée (à partir de 1)
    distance_depuis_precedent_km: float   # 0 pour le premier arrêt d'une rotation sans dépôt
    depasse_citerne: bool = False
    pleins_necessaires: int | None = None  # arrêt plus gros que la citerne : nombre de pleins


@dataclass(frozen=True)
class Rotation:
    numero: int
    depart: Point
    arrets: list[ArretPlanifie]
    volume_l: float
    distance_km: float                 # du départ au dernier arrêt
    retour_depot_km: float | None      # None sans dépôt


@dataclass(frozen=True)
class PlanTournee:
    rotations: list[Rotation]
    volume_total_l: float
    distance_totale_km: float          # retours au dépôt compris
    arrets_sans_volume: int


@dataclass(frozen=True)
class ParametresTournee:
    depot: Point | None = None
    capacite_citerne_l: float | None = None


def haversine_km(a: Point, b: Point) -> float:
    phi1, phi2 = math.radians(a.latitude), math.radians(b.latitude)
    dphi = phi2 - phi1
    dlambda = math.radians(b.longitude - a.longitude)
    h = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * RAYON_TERRE_KM * math.asin(min(1.0, math.sqrt(h)))


def cle_priorite(arret: ArretCandidat) -> tuple:
    reserve = arret.reserve_percent if arret.reserve_percent is not None else math.inf
    return arret.priorite, arret.criticite, reserve, arret.espace_id


def prioriser(candidats: Sequence[ArretCandidat]) -> list[ArretCandidat]:
    return sorted(candidats, key=cle_priorite)


def decouper_en_rotations(arrets: Sequence[ArretCandidat], capacite_l: float | None) -> list[list[ArretCandidat]]:
    """Arrêts (déjà priorisés) répartis par plein de citerne, dans l'ordre. Un arrêt sans volume connu ne
    consomme rien ; un arrêt plus gros que la citerne occupe seul sa rotation (plusieurs pleins)."""
    if not arrets:
        return []
    if capacite_l is None or capacite_l <= 0:
        return [list(arrets)]
    rotations: list[list[ArretCandidat]] = [[]]
    volume = 0.0
    for arret in arrets:
        litres = arret.litres or 0.0
        if rotations[-1] and (volume + litres > capacite_l or litres > capacite_l):
            rotations.append([])
            volume = 0.0
        rotations[-1].append(arret)
        volume += litres
        if litres > capacite_l:
            rotations.append([])
            volume = 0.0
    return [r for r in rotations if r]


def plus_proche_voisin(depart: Point, arrets: Sequence[ArretCandidat]) -> list[tuple[ArretCandidat, float]]:
    """Ordre de passage (arrêt, distance depuis le précédent) ; à distance égale, le plus prioritaire."""
    restants = list(arrets)
    position = depart
    ordre: list[tuple[ArretCandidat, float]] = []
    while restants:
        suivant = min(restants, key=lambda a: (haversine_km(position, a.point), cle_priorite(a)))
        distance = haversine_km(position, suivant.point)
        ordre.append((suivant, distance))
        restants.remove(suivant)
        position = suivant.point
    return ordre


def planifier_tournee(candidats: Sequence[ArretCandidat], depot: Point | None = None,
                      capacite_l: float | None = None) -> PlanTournee:
    rotations: list[Rotation] = []
    rang = 0
    for numero, groupe in enumerate(decouper_en_rotations(prioriser(candidats), capacite_l), start=1):
        depart = depot or groupe[0].point
        planifies = []
        for arret, distance in plus_proche_voisin(depart, groupe):
            rang += 1
            depasse = capacite_l is not None and capacite_l > 0 and (arret.litres or 0) > capacite_l
            planifies.append(ArretPlanifie(
                arret=arret, ordre=rang, distance_depuis_precedent_km=distance, depasse_citerne=depasse,
                pleins_necessaires=math.ceil(arret.litres / capacite_l) if depasse else None,
            ))
        dernier = planifies[-1].arret.point
        rotations.append(Rotation(
            numero=numero, depart=depart, arrets=planifies,
            volume_l=sum(p.arret.litres or 0.0 for p in planifies),
            distance_km=sum(p.distance_depuis_precedent_km for p in planifies),
            retour_depot_km=haversine_km(dernier, depot) if depot is not None else None,
        ))
    return PlanTournee(
        rotations=rotations,
        volume_total_l=sum(r.volume_l for r in rotations),
        distance_totale_km=sum(r.distance_km + (r.retour_depot_km or 0.0) for r in rotations),
        arrets_sans_volume=sum(1 for c in candidats if c.litres is None),
    )


#  Paramètres de l'organisation (JSON)
def _nombre(valeur: Any) -> float | None:
    if isinstance(valeur, bool) or not isinstance(valeur, int | float) or not math.isfinite(valeur):
        return None
    return float(valeur)


def erreurs_parametres_tournee(parametres: Mapping[str, Any]) -> list[str]:
    """Contrôle à l'écriture des clés de la tournée ; liste vide si elles sont valides ou absentes."""
    erreurs = []
    lat, lon = parametres.get(CLE_DEPOT_LAT), parametres.get(CLE_DEPOT_LON)
    if (lat is None) != (lon is None):
        erreurs.append("depot_lat et depot_lon se renseignent ensemble")
    if lat is not None and (_nombre(lat) is None or not -90 <= lat <= 90):
        erreurs.append("depot_lat doit être un nombre de -90 à 90")
    if lon is not None and (_nombre(lon) is None or not -180 <= lon <= 180):
        erreurs.append("depot_lon doit être un nombre de -180 à 180")
    capacite = parametres.get(CLE_CAPACITE)
    if capacite is not None and (_nombre(capacite) is None or not 0 < capacite <= CAPACITE_CITERNE_MAX_L):
        erreurs.append(f"capacite_citerne_l doit être un nombre de litres supérieur à 0 et au plus "
                       f"{CAPACITE_CITERNE_MAX_L}")
    return erreurs


def parametres_tournee(parametres: Mapping[str, Any] | None) -> ParametresTournee:
    """Dépôt et capacité de la citerne ; une valeur absente ou illisible (saisie directe en base) est ignorée."""
    parametres = parametres or {}
    if not isinstance(parametres, Mapping):
        return ParametresTournee()
    lat, lon = _nombre(parametres.get(CLE_DEPOT_LAT)), _nombre(parametres.get(CLE_DEPOT_LON))
    depot = Point(lat, lon) if lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180 \
        else None
    capacite = _nombre(parametres.get(CLE_CAPACITE))
    if capacite is not None and not 0 < capacite <= CAPACITE_CITERNE_MAX_L:
        capacite = None
    return ParametresTournee(depot=depot, capacite_citerne_l=capacite)
