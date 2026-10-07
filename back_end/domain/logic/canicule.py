# Fichier calcul : domain/logic/canicule.py
"""Priorités canicule : espaces fréquentés par un public sensible à la chaleur. Calculs purs.

Sensibilité d'usage d'un espace (saisie manuelle, défaut « aucune ») : école, crèche, EHPAD, hôpital ou autre
public sensible. En vigilance canicule, c'est-à-dire quand la température maximale prévue au point de l'espace
atteint le seuil (33 °C par défaut, paramétrable par organisation) aujourd'hui, demain ou après-demain
(J..J+2, prévision à 7 jours), l'arrosage de ces espaces passe avant tout autre : ombre, fraîcheur et sol
humide autour des publics les plus exposés à la chaleur (enfants en bas âge, personnes âgées, malades).

Le seuil par défaut de 33 °C est un ordre de grandeur des seuils de température maximale du dispositif
national de vigilance canicule (Santé publique France et Météo-France : de l'ordre de 31 à 36 °C selon le
département, à confronter au seuil du département de la collectivité) ; il porte ici sur une seule journée,
sans moyenne sur trois jours ni température minimale : une alerte d'anticipation, pas la vigilance officielle.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from domain.logic.prevision import formater_jour

AUCUNE, ECOLE, CRECHE, EHPAD, HOPITAL, AUTRE = "aucune", "ecole", "creche", "ehpad", "hopital", "autre"
SENSIBILITES = (AUCUNE, ECOLE, CRECHE, EHPAD, HOPITAL, AUTRE)
LIBELLES_SENSIBILITE = {
    AUCUNE: "Aucune", ECOLE: "École", CRECHE: "Crèche", EHPAD: "EHPAD", HOPITAL: "Hôpital",
    AUTRE: "Autre public sensible",
}

CLE_SEUIL = "seuil_canicule_c"           # clé dans organisations.parametres
SEUIL_CANICULE_DEFAUT_C = 33.0
SEUIL_CANICULE_MIN_C, SEUIL_CANICULE_MAX_C = 25.0, 45.0
# Fenêtre de vigilance : aujourd'hui (J), demain et après-demain
HORIZON_CANICULE_JOURS = 2

METHODE = ("Vigilance canicule : température maximale prévue au point de l'espace (Open-Meteo) au moins égale au "
           "seuil de l'organisation, aujourd'hui, demain ou après-demain. Les espaces fréquentés par un public "
           "sensible (école, crèche, EHPAD, hôpital, autre) passent alors en tête des priorités d'arrosage. Seuil "
           "par défaut de 33 °C, à aligner sur le seuil de vigilance canicule du département.")


@dataclass(frozen=True)
class VigilanceCanicule:
    """Chaleur prévue au point d'un espace sur J..J+2."""
    jour: date                    # premier jour au seuil ou au-delà
    temperature_max_c: float      # maximum prévu sur la fenêtre
    jour_le_plus_chaud: date
    jours: tuple[date, ...]       # jours au seuil ou au-delà
    seuil_c: float


def est_sensible(sensibilite: str | None) -> bool:
    return sensibilite in SENSIBILITES and sensibilite != AUCUNE


def libelle_sensibilite(sensibilite: str | None) -> str:
    return LIBELLES_SENSIBILITE.get(sensibilite or AUCUNE, LIBELLES_SENSIBILITE[AUCUNE])


def detecter_canicule(previsions: Sequence[Any], aujourd_hui: date,
                      seuil_c: float = SEUIL_CANICULE_DEFAUT_C) -> VigilanceCanicule | None:
    """Vigilance si un jour de J..J+2 atteint le seuil. Chaque prévision expose jour et temperature_max_c
    (None : inconnue, ignorée). None sans jour au seuil ou sans température prévue."""
    fin = aujourd_hui + timedelta(days=HORIZON_CANICULE_JOURS)
    fenetre = sorted(
        ((p.jour, float(p.temperature_max_c)) for p in previsions
         if aujourd_hui <= p.jour <= fin and _nombre(getattr(p, "temperature_max_c", None)) is not None),
        key=lambda jt: jt[0],
    )
    chauds = tuple(jour for jour, temperature in fenetre if temperature >= seuil_c)
    if not chauds:
        return None
    jour_max, temperature_max = max(fenetre, key=lambda jt: (jt[1], -jt[0].toordinal()))
    return VigilanceCanicule(jour=chauds[0], temperature_max_c=temperature_max, jour_le_plus_chaud=jour_max,
                             jours=chauds, seuil_c=seuil_c)


def episode_de_chaleur(vigilances: Sequence[VigilanceCanicule]) -> VigilanceCanicule | None:
    """Synthèse de plusieurs points : premier jour au seuil et maximum prévu, tous points confondus."""
    if not vigilances:
        return None
    plus_chaud = max(vigilances, key=lambda v: (v.temperature_max_c, -v.jour_le_plus_chaud.toordinal()))
    jours = tuple(sorted({j for v in vigilances for j in v.jours}))
    return VigilanceCanicule(jour=jours[0], temperature_max_c=plus_chaud.temperature_max_c,
                             jour_le_plus_chaud=plus_chaud.jour_le_plus_chaud, jours=jours,
                             seuil_c=plus_chaud.seuil_c)


def prioritaire_canicule(sensibilite: str | None, vigilance: VigilanceCanicule | None) -> bool:
    """Espace à servir en premier : public sensible et chaleur prévue à son point."""
    return vigilance is not None and est_sensible(sensibilite)


def _degres(valeur: float) -> str:
    return f"{valeur:.1f}".replace(".", ",").removesuffix(",0")


def texte_canicule(vigilance: VigilanceCanicule, aujourd_hui: date) -> str:
    """« Épisode de chaleur prévu : 35 °C attendus le jeudi 8 octobre (seuil 33 °C). »"""
    decalage = (vigilance.jour_le_plus_chaud - aujourd_hui).days
    quand = {0: "aujourd'hui", 1: "demain"}.get(decalage, f"le {formater_jour(vigilance.jour_le_plus_chaud)}")
    return (f"Épisode de chaleur prévu : {_degres(vigilance.temperature_max_c)} °C attendus {quand} "
            f"(seuil {_degres(vigilance.seuil_c)} °C).")


#  Paramètres de l'organisation (JSON)
def _nombre(valeur: Any) -> float | None:
    if isinstance(valeur, bool) or not isinstance(valeur, int | float) or not math.isfinite(valeur):
        return None
    return float(valeur)


def erreurs_parametres_canicule(parametres: Mapping[str, Any]) -> list[str]:
    """Contrôle à l'écriture du seuil ; liste vide s'il est valide ou absent."""
    seuil = parametres.get(CLE_SEUIL)
    if seuil is not None and (_nombre(seuil) is None or not SEUIL_CANICULE_MIN_C <= seuil <= SEUIL_CANICULE_MAX_C):
        return [f"{CLE_SEUIL} doit être un nombre de {SEUIL_CANICULE_MIN_C:.0f} à {SEUIL_CANICULE_MAX_C:.0f} °C"]
    return []


def seuil_canicule(parametres: Mapping[str, Any] | None) -> float:
    """Seuil de l'organisation ; absent ou illisible (saisie directe en base) : le défaut."""
    if not isinstance(parametres, Mapping):
        return SEUIL_CANICULE_DEFAUT_C
    seuil = _nombre(parametres.get(CLE_SEUIL))
    if seuil is None or not SEUIL_CANICULE_MIN_C <= seuil <= SEUIL_CANICULE_MAX_C:
        return SEUIL_CANICULE_DEFAUT_C
    return seuil
