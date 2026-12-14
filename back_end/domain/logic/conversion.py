# Fichier calcul : domain/logic/conversion.py
"""Simulateur de conversion d'un espace vers un couvert végétal plus sobre en eau. Calculs purs.

Besoin en eau annuel d'arrosage (méthode WUCOLS, « landscape water requirement ») :
    besoin (mm/an)  = ET0 annuelle × KL
    volume (m³/an)  = besoin × surface ÷ efficacité de l'arrosage ÷ 1 000
La pluie n'est pas déduite : c'est le besoin brut d'un arrosage qui couvrirait seul l'évapotranspiration, un
majorant du volume réellement versé (les pluies de printemps et d'automne en couvrent une partie). L'économie
relative (1 − KL cible ÷ KL actuel) ne dépend ni du climat ni de la surface ; les volumes et les euros sont des
ordres de grandeur à confronter aux compteurs (rapport d'impact).

Coefficients paysagers KL des couverts cibles (milieu des catégories WUCOLS, Water Use Classification of
Landscape Species, université de Californie à Davis, wucols.ucdavis.edu ; méthode de Costello, Matheny et Clark,
« A Guide to Estimating Irrigation Water Needs of Landscape Plantings in California », 2000) :
- gazon (graminées de saison fraîche, entretien courant) : 0,8 (catégorie « élevée », 0,7 à 0,9) ;
- prairie, fauche tardive : 0,4 (bas de la catégorie « modérée », 0,4 à 0,6 : couvert haut, plus enraciné,
  qui tolère de jaunir l'été) ;
- arbustes sur paillage : 0,35 (entre « modérée » et « faible » : le paillis limite l'évaporation du sol) ;
- massif sec, vivaces méditerranéennes : 0,3 (haut de la catégorie « faible », 0,1 à 0,3).
Le climat de la Californie n'est pas celui de la France : ces valeurs restent à faire valider par un agronome
partenaire, comme les tables du moteur FAO-56.

ET0 annuelle de référence : celle des bilans conservés de l'espace sur les 365 derniers jours s'il y en a au moins
300 (ramenée à 365 jours), sinon une ET0 annuelle climatique par défaut (750 mm/an, paramétrable par organisation :
ordre de grandeur de l'évapotranspiration de référence Penman-Monteith en France métropolitaine, d'environ 600 mm
dans le Nord-Ouest à plus de 1 000 mm sur le pourtour méditerranéen).
"""
from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

GAZON, PRAIRIE, MASSIF_SEC, PAILLAGE_ARBUSTIF = "gazon", "prairie_fauche_tardive", "massif_sec", "paillage_arbustif"


@dataclass(frozen=True)
class Couvert:
    code: str
    libelle: str
    kl: float
    categorie_wucols: str


COUVERTS: dict[str, Couvert] = {
    GAZON: Couvert(GAZON, "Gazon", 0.8, "élevée (0,7 à 0,9)"),
    PRAIRIE: Couvert(PRAIRIE, "Prairie, fauche tardive", 0.4, "modérée (0,4 à 0,6)"),
    PAILLAGE_ARBUSTIF: Couvert(PAILLAGE_ARBUSTIF, "Arbustes sur paillage", 0.35, "entre modérée et faible"),
    MASSIF_SEC: Couvert(MASSIF_SEC, "Massif sec, vivaces méditerranéennes", 0.3, "faible (0,1 à 0,3)"),
}

CLE_ET0 = "et0_annuelle_defaut_mm"     # clé dans organisations.parametres
ET0_ANNUELLE_DEFAUT_MM = 750.0
ET0_ANNUELLE_MIN_MM, ET0_ANNUELLE_MAX_MM = 300.0, 2000.0
JOURS_ANNEE = 365
JOURS_BILANS_MIN = 300                 # bilans conservés nécessaires pour une ET0 propre à l'espace

SOURCE_BILANS, SOURCE_DEFAUT = "bilans", "defaut"

METHODE = (
    "Besoin annuel d'arrosage = ET0 annuelle × coefficient paysager KL × surface ÷ efficacité de l'arrosage "
    "(méthode WUCOLS, université de Californie à Davis). La pluie n'est pas déduite : besoin brut, majorant du "
    "volume réellement versé ; l'économie relative (1 − KL cible ÷ KL actuel) est la plus sûre. KL des couverts : "
    "gazon 0,8 ; prairie à fauche tardive 0,4 ; arbustes sur paillage 0,35 ; massif sec 0,3 (catégories WUCOLS, à "
    "faire valider par un agronome). Euros : eau du réseau seulement, au prix du m³ de l'organisation.")
METHODE_ET0_BILANS = ("ET0 annuelle des bilans hydriques conservés de l'espace sur les 365 derniers jours "
                      "(Open-Meteo, Penman-Monteith FAO-56), ramenée à 365 jours.")
METHODE_ET0_DEFAUT = ("ET0 annuelle climatique par défaut ({valeur} mm/an, paramètre de l'organisation) : moins de "
                      "{minimum} jours de bilans conservés pour cet espace. Ordre de grandeur pour la France "
                      "métropolitaine (environ 600 mm dans le Nord-Ouest, plus de 1 000 mm sur le pourtour "
                      "méditerranéen).")


@dataclass(frozen=True)
class Et0Reference:
    valeur_mm: float
    source: str            # SOURCE_BILANS ou SOURCE_DEFAUT
    jours_bilans: int
    methode: str


@dataclass(frozen=True)
class BesoinAnnuel:
    kl: float
    mm: float              # ET0 × KL
    m3: float | None       # None sans surface connue


@dataclass(frozen=True)
class SimulationConversion:
    couvert_cible: Couvert
    et0: Et0Reference
    efficacite: float
    actuel: BesoinAnnuel
    apres: BesoinAnnuel
    economie_mm: float
    economie_m3: float | None
    economie_eur: float | None
    economie_pct: float | None     # None si le KL actuel est nul
    eau_payante: bool
    prix_m3_eur: float
    texte: str
    avertissements: tuple[str, ...]


def _nombre(valeur: Any) -> float | None:
    if isinstance(valeur, bool) or not isinstance(valeur, int | float) or not math.isfinite(valeur):
        return None
    return float(valeur)


def _fr(valeur: float, decimales: int = 0) -> str:
    texte = f"{valeur:,.{decimales}f}".replace(",", " ").replace(".", ",")
    return texte.removesuffix(",0") if decimales == 1 else texte


def _coefficient(valeur: float) -> str:
    """0,8 ; 0,35 ; 1."""
    return f"{valeur:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def et0_annuelle_de_reference(somme_et0_mm: float, jours_bilans: int,
                              defaut_mm: float = ET0_ANNUELLE_DEFAUT_MM) -> Et0Reference:
    """ET0 des bilans (au moins JOURS_BILANS_MIN jours sur l'année écoulée, ramenée à 365 jours), sinon le défaut."""
    if jours_bilans >= JOURS_BILANS_MIN and somme_et0_mm > 0:
        return Et0Reference(somme_et0_mm * JOURS_ANNEE / jours_bilans, SOURCE_BILANS, jours_bilans,
                            METHODE_ET0_BILANS)
    return Et0Reference(defaut_mm, SOURCE_DEFAUT, jours_bilans,
                        METHODE_ET0_DEFAUT.format(valeur=_fr(defaut_mm), minimum=JOURS_BILANS_MIN))


def besoin_annuel(et0_annuelle_mm: float, kl: float, surface_m2: float | None, efficacite: float) -> BesoinAnnuel:
    mm = et0_annuelle_mm * kl
    m3 = mm * surface_m2 / efficacite / 1000 if surface_m2 and surface_m2 > 0 and efficacite > 0 else None
    return BesoinAnnuel(kl=kl, mm=mm, m3=m3)


def simuler_conversion(
    nom_espace: str,
    kl_actuel: float,
    couvert_cible: Couvert,
    et0: Et0Reference,
    surface_m2: float | None,
    efficacite: float,
    prix_m3_eur: float,
    eau_payante: bool,
) -> SimulationConversion:
    """Besoin actuel (KL de l'espace) et après conversion, économies en mm, m³ et € par an (voir le module).

    eau_payante : eau du réseau ; forage, rivière et eau de récupération ne sont pas chiffrées en euros (0 €),
    comme dans le rapport d'impact."""
    actuel = besoin_annuel(et0.valeur_mm, kl_actuel, surface_m2, efficacite)
    apres = besoin_annuel(et0.valeur_mm, couvert_cible.kl, surface_m2, efficacite)
    economie_mm = actuel.mm - apres.mm
    economie_m3 = actuel.m3 - apres.m3 if actuel.m3 is not None and apres.m3 is not None else None
    economie_eur = None if economie_m3 is None else (economie_m3 * prix_m3_eur if eau_payante else 0.0)
    economie_pct = (1 - couvert_cible.kl / kl_actuel) * 100 if kl_actuel > 0 else None

    avertissements = []
    if economie_m3 is None:
        avertissements.append("Surface de l'espace inconnue : seul le besoin en mm par an est calculé. Renseignez sa "
                              "surface pour obtenir les m³ et les euros.")
    if et0.source == SOURCE_DEFAUT:
        avertissements.append(f"ET0 annuelle par défaut ({_fr(et0.valeur_mm)} mm/an) : {et0.jours_bilans} jour(s) "
                              f"de bilans conservés sur l'année écoulée, {JOURS_BILANS_MIN} nécessaires pour une ET0 "
                              "propre à l'espace.")
    if not eau_payante:
        avertissements.append("Eau non prélevée sur le réseau (forage, rivière ou récupération) : économie non "
                              "chiffrée en euros.")
    if economie_mm < 0:
        avertissements.append("Le couvert cible demande plus d'eau que le couvert actuel : la conversion "
                              "augmenterait le besoin.")
    elif economie_mm == 0:
        avertissements.append("Le couvert cible a le même coefficient que le couvert actuel : aucune économie.")

    texte = _texte(nom_espace, kl_actuel, couvert_cible, economie_m3, economie_eur, economie_pct, economie_mm,
                   prix_m3_eur, eau_payante)
    return SimulationConversion(
        couvert_cible=couvert_cible, et0=et0, efficacite=efficacite, actuel=actuel, apres=apres,
        economie_mm=economie_mm, economie_m3=economie_m3, economie_eur=economie_eur, economie_pct=economie_pct,
        eau_payante=eau_payante, prix_m3_eur=prix_m3_eur, texte=texte, avertissements=tuple(avertissements),
    )


def _texte(nom: str, kl_actuel: float, cible: Couvert, economie_m3: float | None, economie_eur: float | None,
           economie_pct: float | None, economie_mm: float, prix: float, eau_payante: bool) -> str:
    debut = (f"Convertir « {nom} » (KL {_coefficient(kl_actuel)}) en {cible.libelle.lower()} "
             f"(KL {_coefficient(cible.kl)})")
    if economie_mm <= 0:
        return f"{debut} n'économiserait pas d'eau : le couvert cible n'est pas plus sobre."
    pourcentage = f" ({_fr(economie_pct)} % du besoin)" if economie_pct is not None else ""
    if economie_m3 is None:
        return f"{debut} économiserait environ {_fr(economie_mm)} mm d'arrosage par an{pourcentage}."
    texte = f"{debut} économiserait environ {_fr(economie_m3)} m³ d'eau par an{pourcentage}"
    if eau_payante and economie_eur is not None:
        texte += f", soit environ {_fr(economie_eur)} € par an (au prix de {_fr(prix, 2)} €/m³)"
    return texte + "."


#  Paramètres de l'organisation (JSON)
def erreurs_parametres_conversion(parametres: Mapping[str, Any]) -> list[str]:
    """Contrôle à l'écriture de l'ET0 annuelle par défaut ; liste vide si elle est valide ou absente."""
    valeur = parametres.get(CLE_ET0)
    if valeur is not None and (_nombre(valeur) is None or not ET0_ANNUELLE_MIN_MM <= valeur <= ET0_ANNUELLE_MAX_MM):
        return [f"{CLE_ET0} doit être un nombre de {ET0_ANNUELLE_MIN_MM:.0f} à {ET0_ANNUELLE_MAX_MM:.0f} mm par an"]
    return []


def et0_annuelle_par_defaut(parametres: Mapping[str, Any] | None) -> float:
    """ET0 annuelle climatique de l'organisation ; absente ou illisible (saisie directe en base) : 750 mm/an."""
    if not isinstance(parametres, Mapping):
        return ET0_ANNUELLE_DEFAUT_MM
    valeur = _nombre(parametres.get(CLE_ET0))
    if valeur is None or not ET0_ANNUELLE_MIN_MM <= valeur <= ET0_ANNUELLE_MAX_MM:
        return ET0_ANNUELLE_DEFAUT_MM
    return valeur
