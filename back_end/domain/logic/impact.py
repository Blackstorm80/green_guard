# Fichier calcul : domain/logic/impact.py
"""Comptabilité de l'eau et rapport d'impact : prouver les économies, chiffre par chiffre.

Calculs purs (aucun accès à la base ni au réseau), sur une période et pour chaque espace :
- besoin théorique : somme, jour par jour, de (ET0 × KL − pluie efficace) quand elle est positive (ET0 × KL est
  l'évapotranspiration sans stress, pas l'ETc du bilan réduite par Ks : un besoin, pas une consommation) ;
- volume recommandé : doses que GreenGuard aurait recommandées (réserve rejouée sans arrosage, remise à la
  capacité au champ dès que l'épuisement dépasse la réserve facilement utilisable), à l'efficacité du système ;
- volume réel : arrosages terminés saisis avec leur volume ;
- volume de référence : pratique d'avant GreenGuard déclarée par la collectivité (mm par semaine en saison, ou
  volume annuel historique), à défaut une estimation (besoin théorique ÷ efficacité) ;
- économies = référence − réel des espaces comparés, en m³ et en euros (eau du réseau seulement) ; taux de
  couverture du besoin ; « climat constant » : réel et référence rapportés au besoin de la même période (le
  climat n'est neutralisé que pour une référence qui suit le besoin, c'est-à-dire estimée). Les rapports au
  besoin ne portent que sur les jours ayant un bilan FAO-56 (eau versée, besoin et référence de ces jours-là),
  et seulement sur les espaces de surface connue qui en ont au moins un : un besoin inconnu n'est pas nul ;
- énergie de rafraîchissement par évapotranspiration (estimation physique) et carbone (majorant, B01).
Chaque chiffre porte sa méthode (texte court) et son niveau de fiabilité.
"""
from __future__ import annotations

import calendar
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from math import isfinite

from domain.logic.bilan_carbone import METHODE_CARBONE, co2_absorbe_jour_kg
from domain.logic.fao56 import OPTIMAL
from domain.logic.prevision import MOIS
from domain.logic.secheresse import RESEAU

CLE_PARAMETRES = "impact"   # clé des paramètres dans organisations.parametres

# Prix du m³ par défaut : ordre de grandeur d'un prix de l'eau potable facturé en France, à remplacer par le
# tarif réellement payé par la collectivité (facture du service d'eau ; assainissement compris ou non)
PRIX_M3_DEFAUT_EUR = 3.50
NOTE_PRIX = ("Prix par défaut de 3,50 €/m³ : ordre de grandeur du prix de l'eau potable en France. Renseignez le "
             "tarif réellement payé par la collectivité (facture du service d'eau), assainissement compris ou non "
             "selon le contrat des compteurs d'arrosage.")
PRIX_M3_MAX_EUR = 50.0
MOIS_DEBUT_SAISON_DEFAUT, MOIS_FIN_SAISON_DEFAUT = 4, 10   # avril à octobre

REFERENCE_MM_SEMAINE = "mm_semaine"           # pratique déclarée : mm par semaine pendant la saison
REFERENCE_VOLUME_ANNUEL = "volume_annuel_m3"  # volume annuel historique (factures, compteurs), en m³
TYPES_REFERENCE = (REFERENCE_MM_SEMAINE, REFERENCE_VOLUME_ANNUEL)
REFERENCE_MM_SEMAINE_MAX = 200.0
REFERENCE_VOLUME_ANNUEL_MAX = 10_000_000.0

# Chaleur latente de vaporisation de l'eau ≈ 2,45 MJ/kg (FAO-56, λ à 20 °C) ; 1 mm sur 1 m² = 1 kg d'eau ;
# 2,45 MJ = 2,45 / 3,6 kWh ≈ 0,68 kWh
CHALEUR_LATENTE_MJ_KG = 2.45
KWH_PAR_MM_M2 = 0.68

# Niveaux de fiabilité d'un chiffre
MESURE = "mesure"            # volumes saisis par les agents
CALCUL = "calcul"            # moteur FAO-56 et météo, ou différence entre chiffres connus
DECLARATIF = "declaratif"    # valeur déclarée par la collectivité
ESTIMATION = "estimation"    # hypothèse par défaut ou facteur physique forfaitaire

METHODE_BESOIN = (
    "Somme, jour par jour, de l'évapotranspiration sans stress (ET0 × coefficient paysager KL) diminuée de la "
    "pluie efficace, quand elle est positive, × surface : l'eau dont la végétation a besoin pour ne pas "
    "souffrir, et non l'ETc du bilan, qui baisse quand la plante manque d'eau (une consommation). Bilans "
    "FAO-56 de la période ; un jour sans bilan n'est pas compté, un espace sans aucun bilan n'a pas de besoin "
    "calculé.")
METHODE_RECOMMANDE = (
    "Doses que GreenGuard aurait recommandées : réserve du sol rejouée jour par jour sans arrosage, remise à la "
    "capacité au champ dès que l'épuisement dépasse la réserve facilement utilisable, convertie en litres avec "
    "l'efficacité du système d'arrosage (goutte-à-goutte 0,9 ; aspersion 0,75 ; manuel 0,7).")
METHODE_REEL = ("Somme des arrosages terminés saisis avec leur volume (interventions), comptés au jour de leur "
                "réalisation.")
METHODE_REFERENCE_DEFAUT = (
    "Référence non renseignée : comparaison à un arrosage qui compenserait chaque jour l'évapotranspiration non "
    "couverte par la pluie (besoin théorique ÷ efficacité du système). Estimation à remplacer par la pratique "
    "d'arrosage réelle de la collectivité (paramètres de l'impact).")
METHODE_REEL_COMPARE = (
    "Volume réel des seuls espaces comparés à la référence (voir la méthode des économies) : volume de "
    "référence − volume réel comparé = économies.")
METHODE_REEL_JOURS_BILAN = (
    "Eau versée les seuls jours ayant un bilan FAO-56, sur les espaces de surface connue qui en ont au moins un : "
    "même périmètre que le besoin théorique, numérateur du taux de couverture.")
METHODE_COUVERTURE = (
    "Eau versée les jours ayant un bilan FAO-56 ÷ besoin théorique de ces mêmes jours, sur les espaces de surface "
    "connue ayant au moins un bilan FAO-56 (efficacité du système non déduite). Au-dessous de 100 %, la réserve "
    "du sol et un stress toléré ont couvert la différence.")
# Périmètre commun des rapports au besoin (taux de couverture, rapports réel ÷ besoin et référence ÷ besoin)
PERIMETRE_RAPPORTS = (
    " Rapports au besoin calculés sur les jours ayant un bilan FAO-56 des espaces de surface connue (eau versée, "
    "besoin et référence de ces jours-là) ; l'économie relative porte sur les espaces comparés de toute la "
    "période : les deux coïncident quand les bilans couvrent toute la période.")
# Économie relative : 1 − (réel ÷ besoin) ÷ (référence ÷ besoin) = 1 − réel ÷ référence, le besoin s'annule.
# Le climat n'est donc neutralisé que si la référence suit elle-même le besoin de la période (référence estimée).
METHODE_CLIMAT_ESTIMEE = (
    "Économie relative = 1 − volume réel comparé ÷ référence. La référence estimée (besoin ÷ efficacité) suit le "
    "besoin de la période : une saison plus chaude ou plus sèche pèse autant sur la référence que sur le réel, le "
    "climat est neutralisé. Équivaut à 1 − efficacité × (réel ÷ besoin)." + PERIMETRE_RAPPORTS)
METHODE_CLIMAT_MM_SEMAINE = (
    "Économie relative = 1 − volume réel comparé ÷ référence (dans les deux rapports au besoin, le besoin "
    "s'annule). La référence en mm par semaine est un calendrier fixe, qui ne dépend pas du climat : c'est bien "
    "ce qu'aurait versé l'ancienne pratique pendant la période, mais une saison plus sèche réduit les économies "
    "et une saison plus humide les augmente, à gestion égale. Climat non neutralisé : pour comparer des périodes "
    "entre elles, suivre le rapport réel ÷ besoin." + PERIMETRE_RAPPORTS)
METHODE_CLIMAT_VOLUME_ANNUEL = (
    "Économie relative = 1 − volume réel comparé ÷ référence (dans les deux rapports au besoin, le besoin "
    "s'annule). Le volume annuel historique a été versé sous le climat d'une autre année, que GreenGuard ne "
    "connaît pas : aucune correction climatique n'est appliquée ; une année plus sèche que l'année de référence "
    "réduit les économies, une année plus humide les augmente. Climat non neutralisé : pour comparer des périodes "
    "entre elles, suivre le rapport réel ÷ besoin." + PERIMETRE_RAPPORTS)
METHODE_ENERGIE = (
    "Chaleur absorbée par l'évapotranspiration réelle des espaces (ETc des bilans) : 1 mm sur 1 m² = 1 kg d'eau "
    "évaporée, chaleur latente 2,45 MJ/kg, soit 0,68 kWh par mm et par m². Estimation physique de l'énergie "
    "soustraite à l'air ambiant, pas une économie de climatisation. Espaces de surface connue ayant au moins un "
    "bilan FAO-56.")
METHODE_CARBONE_PERIODE = METHODE_CARBONE + " Somme sur les jours de la période ayant un bilan."
METHODE_SANTE = ("Espaces dont le dernier bilan hydrique du mois est « Optimal », parmi ceux qui ont un bilan "
                 "ce mois-ci.")


# --- Paramètres de l'organisation ------------------------------------------------------------------

@dataclass(frozen=True)
class ReferenceArrosage:
    type: str      # REFERENCE_MM_SEMAINE ou REFERENCE_VOLUME_ANNUEL
    valeur: float  # mm par semaine, ou m³ par an


@dataclass(frozen=True)
class ParametresImpact:
    prix_m3_eur: float = PRIX_M3_DEFAUT_EUR
    reference: ReferenceArrosage | None = None
    mois_debut_saison: int = MOIS_DEBUT_SAISON_DEFAUT
    mois_fin_saison: int = MOIS_FIN_SAISON_DEFAUT
    prix_personnalise: bool = False


def _nombre_valide(valeur, minimum_exclu: float, maximum: float) -> float | None:
    if isinstance(valeur, bool) or not isinstance(valeur, int | float):
        return None
    valeur = float(valeur)
    return valeur if isfinite(valeur) and minimum_exclu < valeur <= maximum else None


def _mois_valide(valeur) -> int | None:
    return valeur if isinstance(valeur, int) and not isinstance(valeur, bool) and 1 <= valeur <= 12 else None


def _reference(brute) -> ReferenceArrosage | None:
    if not isinstance(brute, dict) or brute.get("type") not in TYPES_REFERENCE:
        return None
    maximum = REFERENCE_MM_SEMAINE_MAX if brute["type"] == REFERENCE_MM_SEMAINE else REFERENCE_VOLUME_ANNUEL_MAX
    valeur = _nombre_valide(brute.get("valeur"), 0.0, maximum)
    return ReferenceArrosage(brute["type"], valeur) if valeur is not None else None


def parametres_impact(parametres: dict | None) -> ParametresImpact:
    """Paramètres lus dans organisations.parametres["impact"] ; une valeur absente ou illisible prend le défaut,
    champ par champ (une référence illisible vaut « non renseignée », jamais une valeur inventée)."""
    brut = (parametres or {}).get(CLE_PARAMETRES)
    if not isinstance(brut, dict):
        return ParametresImpact()
    prix = _nombre_valide(brut.get("prix_m3_eur"), 0.0, PRIX_M3_MAX_EUR)
    saison = brut.get("saison") if isinstance(brut.get("saison"), dict) else {}
    return ParametresImpact(
        prix_m3_eur=prix if prix is not None else PRIX_M3_DEFAUT_EUR,
        reference=_reference(brut.get("reference_arrosage")),
        mois_debut_saison=_mois_valide(saison.get("mois_debut")) or MOIS_DEBUT_SAISON_DEFAUT,
        mois_fin_saison=_mois_valide(saison.get("mois_fin")) or MOIS_FIN_SAISON_DEFAUT,
        prix_personnalise=prix is not None,
    )


def parametres_en_dict(parametres: ParametresImpact) -> dict:
    """Forme lue par l'API (et stockée) des paramètres effectifs."""
    reference = parametres.reference
    return {
        "prix_m3_eur": parametres.prix_m3_eur,
        "reference_arrosage": {"type": reference.type, "valeur": reference.valeur} if reference else None,
        "saison": {"mois_debut": parametres.mois_debut_saison, "mois_fin": parametres.mois_fin_saison},
    }


# --- Saison ------------------------------------------------------------------------------------------

def mois_en_saison(mois: int, debut: int, fin: int) -> bool:
    """Saison de début à fin incluses ; une saison à cheval sur deux années (novembre à février) est permise."""
    return debut <= mois <= fin if debut <= fin else (mois >= debut or mois <= fin)


def jours_en_saison(du: date, au: date, debut: int, fin: int) -> int:
    """Nombre de jours de [du, au] (inclus) dont le mois est dans la saison."""
    total, jour = 0, du
    while jour <= au:
        dernier_du_mois = date(jour.year, jour.month, calendar.monthrange(jour.year, jour.month)[1])
        borne = min(dernier_du_mois, au)
        if mois_en_saison(jour.month, debut, fin):
            total += (borne - jour).days + 1
        jour = borne + timedelta(days=1)
    return total


def jours_de_saison_par_an(debut: int, fin: int) -> int:
    """Longueur de la saison sur une année ordinaire (365 jours) : avril à octobre = 214 jours."""
    return jours_en_saison(date(2025, 1, 1), date(2025, 12, 31), debut, fin)


# --- Données d'entrée --------------------------------------------------------------------------------

@dataclass(frozen=True)
class JourBilan:
    """Termes d'un bilan journalier utiles au rapport. Les termes FAO-56 sont None pour un bilan historique."""
    jour: date
    statut: str
    indice_stress: float
    stress_sanitaire: float | None = None
    et0_mm: float | None = None
    kl: float | None = None
    pluie_efficace_mm: float | None = None
    etc_mm: float | None = None
    taw_mm: float | None = None
    raw_mm: float | None = None
    epuisement_debut_mm: float | None = None

    @property
    def fao56(self) -> bool:
        """Termes complets du moteur FAO-56 : seuls ces bilans comptent dans le besoin et les doses."""
        return None not in (self.et0_mm, self.kl, self.pluie_efficace_mm, self.etc_mm, self.taw_mm, self.raw_mm,
                            self.epuisement_debut_mm)


@dataclass(frozen=True)
class DonneesEspace:
    espace_id: int
    nom: str
    surface_m2: float | None
    efficacite: float
    source_eau: str = RESEAU
    jours: Sequence[JourBilan] = ()
    volumes_par_jour_l: Mapping[date, float] = field(default_factory=dict)   # litres versés, par jour métier
    arrosages: int = 0

    @property
    def volume_reel_l(self) -> float:
        return sum(self.volumes_par_jour_l.values())

    def volume_jours_l(self, jours: Sequence[date]) -> float:
        """Litres versés les jours donnés (ex. les jours ayant un bilan FAO-56)."""
        return sum(self.volumes_par_jour_l.get(jour, 0.0) for jour in set(jours))


# --- Calculs par espace ------------------------------------------------------------------------------

def besoin_theorique_mm(jours: Sequence[JourBilan]) -> float:
    """Σ max(0, ET0 × KL − Pe) sur les bilans FAO-56 : évapotranspiration sans stress non couverte par la pluie."""
    return sum(max(0.0, j.et0_mm * j.kl - j.pluie_efficace_mm) for j in jours if j.fao56)


def doses_recommandees_mm(jours: Sequence[JourBilan]) -> float:
    """Somme des doses de remise à la capacité au champ, déclenchées dès que l'épuisement rejoué sans arrosage
    dépasse la RFU (début du stress, Ks < 1). Point de départ : épuisement de début du premier bilan."""
    fao = sorted((j for j in jours if j.fao56), key=lambda j: j.jour)
    if not fao:
        return 0.0
    epuisement, total = fao[0].epuisement_debut_mm, 0.0
    for j in fao:
        epuisement = min(max(epuisement + j.et0_mm * j.kl - j.pluie_efficace_mm, 0.0), j.taw_mm)
        if epuisement > j.raw_mm:
            total += epuisement
            epuisement = 0.0
    return total


def energie_rafraichissement_kwh(etc_mm: float, surface_m2: float | None) -> float | None:
    """ETc (mm) × surface (m²) × 0,68 kWh/(mm·m²) ; None si la surface est inconnue."""
    if not surface_m2 or surface_m2 <= 0:
        return None
    return etc_mm * surface_m2 * KWH_PAR_MM_M2


def _m3(mm: float, surface_m2: float | None) -> float | None:
    """1 mm sur 1 m² = 1 L ; None si la surface est inconnue."""
    return mm * surface_m2 / 1000.0 if surface_m2 and surface_m2 > 0 else None


@dataclass(frozen=True)
class ImpactEspace:
    espace_id: int
    nom: str
    surface_m2: float | None
    source_eau: str
    jours_avec_bilan: int
    arrosages: int
    besoin_mm: float | None                  # None : aucun bilan FAO-56 sur la période (inconnu, pas nul)
    besoin_m3: float | None                  # None : besoin inconnu ou surface inconnue
    recommande_m3: float | None
    reel_m3: float
    reel_jours_bilan_m3: float               # eau versée les seuls jours ayant un bilan FAO-56
    reference_m3: float | None
    reference_jours_bilan_m3: float | None   # référence des seuls jours ayant un bilan FAO-56
    economies_m3: float | None
    economies_eur: float | None
    taux_couverture_pct: float | None
    energie_kwh: float | None
    co2_kg: float
    dernier_statut: str | None


def references_m3(espaces: Sequence[DonneesEspace], parametres: ParametresImpact, du: date,
                  au: date) -> dict[int, float | None]:
    """Volume de référence de chaque espace sur la période (None : surface inconnue).

    mm par semaine : valeur × jours de saison ÷ 7 × surface. Volume annuel : réparti uniformément sur les jours
    de saison, puis entre les espaces au prorata de leur surface. Sans référence : besoin ÷ efficacité, None
    sans aucun bilan FAO-56 sur la période (un besoin inconnu n'est pas un besoin nul)."""
    if parametres.reference is None:
        return _references_estimees(espaces)
    jours_saison = jours_en_saison(du, au, parametres.mois_debut_saison, parametres.mois_fin_saison)
    return {espace_id: _multiplier(par_jour, jours_saison)
            for espace_id, par_jour in _references_par_jour_de_saison(espaces, parametres).items()}


def references_jours_bilan_m3(espaces: Sequence[DonneesEspace],
                              parametres: ParametresImpact) -> dict[int, float | None]:
    """Volume de référence de chaque espace sur les seuls jours ayant un bilan FAO-56 (rapports au besoin).

    Référence déclarée : même répartition par jour de saison que references_m3, comptée sur les jours de saison
    ayant un bilan. Référence estimée : elle ne couvre déjà que ces jours (None sans bilan FAO-56)."""
    if parametres.reference is None:
        return _references_estimees(espaces)
    par_jour = _references_par_jour_de_saison(espaces, parametres)
    return {e.espace_id: _multiplier(par_jour[e.espace_id], sum(
                1 for j in e.jours if j.fao56 and mois_en_saison(j.jour.month, parametres.mois_debut_saison,
                                                                  parametres.mois_fin_saison)))
            for e in espaces}


def _references_estimees(espaces: Sequence[DonneesEspace]) -> dict[int, float | None]:
    return {e.espace_id: (_diviser(_m3(besoin_theorique_mm(e.jours), e.surface_m2), e.efficacite)
                          if any(j.fao56 for j in e.jours) else None)
            for e in espaces}


def _references_par_jour_de_saison(espaces: Sequence[DonneesEspace],
                                   parametres: ParametresImpact) -> dict[int, float | None]:
    """Référence déclarée d'un jour de saison, par espace (None : surface inconnue)."""
    reference = parametres.reference
    if reference.type == REFERENCE_MM_SEMAINE:
        return {e.espace_id: _m3(reference.valeur / 7.0, e.surface_m2) for e in espaces}
    par_jour = reference.valeur / jours_de_saison_par_an(parametres.mois_debut_saison, parametres.mois_fin_saison)
    surface_totale = sum(e.surface_m2 for e in espaces if _surface_connue(e.surface_m2))
    return {e.espace_id: (par_jour * e.surface_m2 / surface_totale
                          if surface_totale and _surface_connue(e.surface_m2) else None)
            for e in espaces}


def impacts_periode(espaces: Sequence[DonneesEspace], parametres: ParametresImpact, du: date,
                    au: date) -> list[ImpactEspace]:
    """Impact de chaque espace sur la période du..au (références de la période et des jours ayant un bilan)."""
    references = references_m3(espaces, parametres, du, au)
    references_jours = references_jours_bilan_m3(espaces, parametres)
    return [calculer_impact_espace(e, references[e.espace_id], parametres,
                                   reference_jours_bilan_m3=references_jours[e.espace_id]) for e in espaces]


def _multiplier(valeur: float | None, facteur: float) -> float | None:
    return None if valeur is None else valeur * facteur


def _surface_connue(surface_m2: float | None) -> bool:
    return bool(surface_m2) and surface_m2 > 0


def _diviser(numerateur: float | None, denominateur: float | None) -> float | None:
    if numerateur is None or not denominateur:
        return None
    return numerateur / denominateur


def calculer_impact_espace(espace: DonneesEspace, reference_m3: float | None, parametres: ParametresImpact,
                           reference_jours_bilan_m3: float | None = None) -> ImpactEspace:
    """Impact d'un espace. Sans aucun bilan FAO-56, besoin, volume recommandé, énergie et taux de couverture
    sont inconnus (None), jamais nuls. Le taux de couverture rapporte l'eau versée les jours ayant un bilan
    FAO-56 au besoin de ces mêmes jours."""
    fao = [j for j in espace.jours if j.fao56]
    besoin_mm = besoin_theorique_mm(fao) if fao else None
    besoin_m3 = _m3(besoin_mm, espace.surface_m2) if besoin_mm is not None else None
    reel_m3 = espace.volume_reel_l / 1000.0
    reel_jours_bilan_m3 = espace.volume_jours_l([j.jour for j in fao]) / 1000.0
    economies_m3 = reference_m3 - reel_m3 if reference_m3 is not None else None
    economies_eur = None
    if economies_m3 is not None:
        economies_eur = economies_m3 * parametres.prix_m3_eur if espace.source_eau == RESEAU else 0.0
    couverture = _diviser(reel_jours_bilan_m3, besoin_m3)
    dernier = max(espace.jours, key=lambda j: j.jour, default=None)
    return ImpactEspace(
        espace_id=espace.espace_id, nom=espace.nom, surface_m2=espace.surface_m2, source_eau=espace.source_eau,
        jours_avec_bilan=len(fao), arrosages=espace.arrosages, besoin_mm=besoin_mm, besoin_m3=besoin_m3,
        recommande_m3=(_diviser(_m3(doses_recommandees_mm(fao), espace.surface_m2), espace.efficacite)
                       if fao else None),
        reel_m3=reel_m3, reel_jours_bilan_m3=reel_jours_bilan_m3, reference_m3=reference_m3,
        reference_jours_bilan_m3=reference_jours_bilan_m3 if besoin_m3 is not None else None,
        economies_m3=economies_m3, economies_eur=economies_eur,
        taux_couverture_pct=couverture * 100.0 if couverture is not None else None,
        energie_kwh=(energie_rafraichissement_kwh(sum(j.etc_mm for j in fao), espace.surface_m2)
                     if fao else None),
        co2_kg=sum(co2_absorbe_jour_kg(espace.surface_m2, j.indice_stress, j.stress_sanitaire)
                   for j in espace.jours),
        dernier_statut=dernier.statut if dernier else None,
    )


# --- Synthèse de l'organisation ----------------------------------------------------------------------

@dataclass(frozen=True)
class Chiffre:
    valeur: float | None
    unite: str
    methode: str
    fiabilite: str


@dataclass(frozen=True)
class CorrectionClimat:
    rapport_reel_besoin: float | None
    rapport_reference_besoin: float | None
    economie_pct: float | None
    methode: str
    fiabilite: str = CALCUL
    climat_neutralise: bool = False   # vrai seulement pour une référence qui suit le besoin (estimée)


@dataclass(frozen=True)
class SyntheseImpact:
    besoin_theorique: Chiffre
    volume_recommande: Chiffre
    volume_reel: Chiffre
    volume_reference: Chiffre
    volume_reel_compare: Chiffre
    economies_m3: Chiffre
    economies_eur: Chiffre
    volume_reel_jours_bilan: Chiffre
    taux_couverture: Chiffre
    correction_climat: CorrectionClimat
    energie_rafraichissement: Chiffre
    carbone: Chiffre
    reference_estimee: bool
    avertissements: list[str] = field(default_factory=list)


def _somme(valeurs) -> float | None:
    """Somme des valeurs connues ; None si aucune ne l'est."""
    connues = [v for v in valeurs if v is not None]
    return sum(connues) if connues else None


def _nombre(valeur: float, decimales: int = 0) -> str:
    texte = f"{valeur:,.{decimales}f}".replace(",", " ").replace(".", ",")
    return texte.removesuffix("," + "0" * decimales) if decimales else texte


def _prix(prix: float) -> str:
    return f"{prix:.2f}".replace(".", ",")


def methode_reference(parametres: ParametresImpact) -> str:
    reference = parametres.reference
    saison = f"{MOIS[parametres.mois_debut_saison - 1]} à {MOIS[parametres.mois_fin_saison - 1]}"
    if reference is None:
        return METHODE_REFERENCE_DEFAUT
    if reference.type == REFERENCE_MM_SEMAINE:
        return (f"Pratique d'avant GreenGuard déclarée par la collectivité : {_nombre(reference.valeur, 1)} mm par "
                f"semaine pendant la saison ({saison}), × surface de chaque espace.")
    return (f"Volume annuel historique déclaré par la collectivité ({_nombre(reference.valeur)} m³), réparti "
            f"uniformément sur les jours de saison ({saison}) puis entre les espaces au prorata de leur surface.")


def methode_euros(parametres: ParametresImpact) -> str:
    prix = f"{_prix(parametres.prix_m3_eur)} €/m³"
    if not parametres.prix_personnalise:
        prix += ", valeur par défaut : ordre de grandeur à remplacer par le tarif payé par la collectivité"
    return (f"Économies en m³ des espaces alimentés par le réseau d'eau potable × prix du m³ ({prix}). L'eau de "
            "forage, de rivière ou de récupération n'est pas valorisée.")


def methode_economies(parametres: ParametresImpact) -> str:
    """Méthode des économies, avec le périmètre des espaces comparés selon le type de référence."""
    base = ("Volume de référence − volume réel des espaces comparés (« volume réel comparé »). Négatif : plus "
            "d'eau versée que la référence. ")
    reference = parametres.reference
    if reference is None:
        return base + ("Espaces comparés : surface connue et au moins un bilan FAO-56 sur la période (la référence "
                       "estimée ne couvre que les jours ayant un bilan) ; l'eau versée sur les autres espaces "
                       "n'entre pas dans les économies.")
    if reference.type == REFERENCE_VOLUME_ANNUEL:
        return base + ("Le volume annuel couvre tout le patrimoine : tout le volume réel est comparé, y compris "
                       "celui des espaces dont la surface est inconnue.")
    return base + ("Espaces comparés : surface connue ; l'eau versée sur les autres espaces n'entre pas dans les "
                   "économies.")


def methode_climat(parametres: ParametresImpact) -> str:
    reference = parametres.reference
    if reference is None:
        return METHODE_CLIMAT_ESTIMEE
    return METHODE_CLIMAT_VOLUME_ANNUEL if reference.type == REFERENCE_VOLUME_ANNUEL else METHODE_CLIMAT_MM_SEMAINE


@dataclass(frozen=True)
class TotauxEconomies:
    """Économies de l'organisation et périmètre des espaces comparés à la référence."""
    reel_compare_m3: float | None
    economies_m3: float | None
    economies_eur: float | None
    exclus_surface: list[str] = field(default_factory=list)   # non comparés : surface inconnue
    exclus_bilan: list[str] = field(default_factory=list)     # non comparés : aucun bilan FAO-56 (référence estimée)


def totaux_economies(impacts: Sequence[ImpactEspace], parametres: ParametresImpact) -> TotauxEconomies:
    """Somme des économies des espaces dont la référence est calculable.

    Référence en volume annuel : elle couvre tout le patrimoine, l'eau versée sur les espaces sans surface (donc
    sans part de référence) est retranchée aussi ; le total compare alors référence et réel de tous les espaces."""
    compares = [i for i in impacts if i.economies_m3 is not None]
    exclus = [i for i in impacts if i.economies_m3 is None]
    if compares:
        reel = sum(i.reel_m3 for i in compares)
        economies = sum(i.economies_m3 for i in compares)
        euros = sum(i.economies_eur or 0.0 for i in compares)
        reference = parametres.reference
        if reference is not None and reference.type == REFERENCE_VOLUME_ANNUEL:
            reel += sum(i.reel_m3 for i in exclus)
            economies -= sum(i.reel_m3 for i in exclus)
            euros -= sum(i.reel_m3 * parametres.prix_m3_eur for i in exclus if i.source_eau == RESEAU)
            exclus = []
    else:
        reel = economies = euros = None
    return TotauxEconomies(reel, economies, euros, [i.nom for i in exclus if not _surface_connue(i.surface_m2)],
                           [i.nom for i in exclus if _surface_connue(i.surface_m2)])


def couverture_partielle(impacts: Sequence[ImpactEspace], parametres: ParametresImpact,
                         jours_periode: int | None) -> list[str]:
    """Espaces dont la référence estimée ne couvre qu'une partie de la période (bilans FAO-56 manquants) : le
    volume réel couvre toute la période, leurs économies sont sous-estimées."""
    if parametres.reference is not None or not jours_periode:
        return []
    return [i.nom for i in impacts if i.reference_m3 is not None and 0 < i.jours_avec_bilan < jours_periode]


def espaces_rapportes_au_besoin(impacts: Sequence[ImpactEspace]) -> list[ImpactEspace]:
    """Périmètre des rapports au besoin : surface connue et au moins un bilan FAO-56 sur la période."""
    return [i for i in impacts if i.besoin_m3 is not None]


def bilans_partiels(impacts: Sequence[ImpactEspace], jours_periode: int | None) -> list[ImpactEspace]:
    """Espaces du périmètre des rapports au besoin dont les bilans FAO-56 ne couvrent qu'une partie de la période
    (quel que soit le type de référence) : leurs rapports au besoin ne comptent que les jours ayant un bilan."""
    if not jours_periode:
        return []
    return [i for i in espaces_rapportes_au_besoin(impacts) if i.jours_avec_bilan < jours_periode]


def _liste(noms: Sequence[str]) -> str:
    return f"{len(noms)} espace(s) ({', '.join(noms[:5])}{'…' if len(noms) > 5 else ''})"


def synthese_impact(impacts: Sequence[ImpactEspace], parametres: ParametresImpact,
                    jours_periode: int | None = None) -> SyntheseImpact:
    """Totaux de l'organisation sur une période de jours_periode jours ; les espaces sans surface (et, pour une
    référence estimée, sans bilan FAO-56) n'entrent pas dans les volumes calculés ni dans les économies ; les
    rapports au besoin ne portent que sur les jours ayant un bilan FAO-56 des espaces de surface connue (signalé)."""
    reference_estimee = parametres.reference is None
    fiabilite_reference = ESTIMATION if reference_estimee else DECLARATIF
    fiabilite_economies = ESTIMATION if reference_estimee else CALCUL
    reel = sum(i.reel_m3 for i in impacts)
    reference = _somme(i.reference_m3 for i in impacts)
    totaux = totaux_economies(impacts, parametres)
    # Rapports au besoin : eau versée, besoin et référence des mêmes jours (ayant un bilan FAO-56), sur les mêmes
    # espaces (surface connue, au moins un bilan FAO-56) ; un besoin inconnu n'est jamais compté nul
    rapportes = espaces_rapportes_au_besoin(impacts)
    besoin = _somme(i.besoin_m3 for i in rapportes)
    reel_jours_bilan = sum(i.reel_jours_bilan_m3 for i in rapportes) if rapportes else None
    couverture = _diviser(reel_jours_bilan, besoin)
    rapport_reference = _diviser(_somme(i.reference_jours_bilan_m3 for i in rapportes), besoin)
    # Économie relative = 1 − réel comparé ÷ référence (le besoin s'annule entre les deux rapports)
    economie_relative = None
    if totaux.economies_m3 is not None and reference:
        economie_relative = totaux.economies_m3 / reference * 100.0

    avertissements = []
    sans_surface = [i.nom for i in impacts if not _surface_connue(i.surface_m2)]
    if sans_surface:
        avertissements.append(f"Surface inconnue pour {_liste(sans_surface)} : besoin, référence et énergie non "
                              "calculés pour ces espaces.")
    sans_bilan = [i.nom for i in impacts if i.jours_avec_bilan == 0]
    if sans_bilan:
        suite = (" ; sans référence renseignée, leurs économies ne sont pas calculables (la référence estimée "
                 "repose sur les bilans)") if reference_estimee else ""
        avertissements.append(f"Aucun bilan FAO-56 sur la période pour {_liste(sans_bilan)} : besoin, volume "
                              "recommandé et énergie inconnus, espaces exclus du taux de couverture et des rapports "
                              f"au besoin{suite}.")
    partiels = bilans_partiels(impacts, jours_periode)
    if partiels:
        hors_bilan = sum(i.reel_m3 - i.reel_jours_bilan_m3 for i in partiels)
        message = (f"Bilans FAO-56 sur une partie de la période seulement pour {_liste([i.nom for i in partiels])} "
                   ": le taux de couverture et les rapports au besoin ne comptent que les jours ayant un bilan")
        if round(hors_bilan, 1) > 0:
            message += f" ({_nombre(hors_bilan, 1)} m³ versés les autres jours n'y entrent pas)"
        if reference_estimee:
            message += (" ; la référence estimée ne couvre aussi que ces jours, le volume réel toute la période : "
                        "leurs économies sont sous-estimées")
        avertissements.append(message + ".")
    exclus = totaux.exclus_surface + totaux.exclus_bilan
    if exclus and totaux.economies_m3 is not None:
        reel_exclus = reel - (totaux.reel_compare_m3 or 0.0)
        avertissements.append(
            f"Économies calculées sur {len(impacts) - len(exclus)} espace(s) sur {len(impacts)} : "
            f"{_nombre(reel_exclus, 1)} m³ versés sur les autres ne sont pas comparés à la référence (volume réel "
            "comparé ≠ volume réel).")
    if reference_estimee:
        avertissements.append("Référence d'arrosage non renseignée : les économies sont une estimation.")

    return SyntheseImpact(
        besoin_theorique=Chiffre(besoin, "m³", METHODE_BESOIN, CALCUL),
        volume_recommande=Chiffre(_somme(i.recommande_m3 for i in impacts), "m³", METHODE_RECOMMANDE, CALCUL),
        volume_reel=Chiffre(reel, "m³", METHODE_REEL, MESURE),
        volume_reference=Chiffre(reference, "m³", methode_reference(parametres), fiabilite_reference),
        volume_reel_compare=Chiffre(totaux.reel_compare_m3, "m³", METHODE_REEL_COMPARE, MESURE),
        economies_m3=Chiffre(totaux.economies_m3, "m³", methode_economies(parametres), fiabilite_economies),
        economies_eur=Chiffre(totaux.economies_eur, "€", methode_euros(parametres),
                              fiabilite_economies if parametres.prix_personnalise else ESTIMATION),
        volume_reel_jours_bilan=Chiffre(reel_jours_bilan, "m³", METHODE_REEL_JOURS_BILAN, MESURE),
        taux_couverture=Chiffre(couverture * 100.0 if couverture is not None else None, "%", METHODE_COUVERTURE,
                                CALCUL),
        correction_climat=CorrectionClimat(couverture, rapport_reference, economie_relative,
                                           methode_climat(parametres), fiabilite_economies,
                                           climat_neutralise=reference_estimee),
        energie_rafraichissement=Chiffre(_somme(i.energie_kwh for i in impacts), "kWh", METHODE_ENERGIE,
                                         ESTIMATION),
        carbone=Chiffre(sum(i.co2_kg for i in impacts), "kg CO2", METHODE_CARBONE_PERIODE, ESTIMATION),
        reference_estimee=reference_estimee,
        avertissements=avertissements,
    )


# --- Bulletin mensuel pour l'élu ---------------------------------------------------------------------

def bornes_du_mois(mois: date, aujourd_hui: date) -> tuple[date, date, bool]:
    """Premier et dernier jour du mois (arrêté à aujourd'hui pour le mois en cours) et « mois en cours »."""
    premier = mois.replace(day=1)
    dernier = date(premier.year, premier.month, calendar.monthrange(premier.year, premier.month)[1])
    en_cours = premier <= aujourd_hui <= dernier
    return premier, min(dernier, aujourd_hui), en_cours


def mois_precedent(mois: date) -> date:
    return (mois.replace(day=1) - timedelta(days=1)).replace(day=1)


def periode_de_comparaison(premier: date, au: date, en_cours: bool) -> tuple[date, date]:
    """Période du mois précédent comparée au mois : le mois entier, ou pour le mois en cours (arrêté au jour
    « au ») ses premiers jours jusqu'au même quantième (borné à la fin du mois précédent)."""
    debut = mois_precedent(premier)
    dernier = calendar.monthrange(debut.year, debut.month)[1]
    return debut, debut.replace(day=min(au.day, dernier) if en_cours else dernier)


def libelle_mois(mois: date) -> str:
    return f"{MOIS[mois.month - 1]} {mois.year}"


def variation_pct(actuel: float | None, precedent: float | None) -> float | None:
    """Évolution relative ; None si l'un manque ou si le mois précédent est nul."""
    if actuel is None or precedent is None or precedent == 0:
        return None
    return (actuel - precedent) / abs(precedent) * 100.0


@dataclass(frozen=True)
class SanteMois:
    bonne_sante: int
    suivis: int

    @property
    def pourcentage(self) -> float | None:
        return self.bonne_sante / self.suivis * 100.0 if self.suivis else None


def sante_du_mois(impacts: Sequence[ImpactEspace]) -> SanteMois:
    suivis = [i for i in impacts if i.dernier_statut is not None]
    return SanteMois(bonne_sante=sum(1 for i in suivis if i.dernier_statut == OPTIMAL), suivis=len(suivis))


@dataclass(frozen=True)
class ChiffresMois:
    mois: date
    eau_consommee_m3: float
    eau_economisee_m3: float | None
    euros_economises: float | None
    sante: SanteMois
    espaces: int = 0                  # espaces de l'organisation
    exclus_surface: int = 0           # non comparés à la référence : surface inconnue
    exclus_bilan: int = 0             # non comparés : aucun bilan FAO-56 (référence estimée)
    couverture_partielle: int = 0     # référence estimée sur une partie des jours seulement
    au: date | None = None            # dernier jour compté


def chiffres_du_mois(mois: date, au: date, impacts: Sequence[ImpactEspace], parametres: ParametresImpact,
                     jours_periode: int) -> ChiffresMois:
    totaux = totaux_economies(impacts, parametres)
    return ChiffresMois(
        mois=mois, eau_consommee_m3=sum(i.reel_m3 for i in impacts), eau_economisee_m3=totaux.economies_m3,
        euros_economises=totaux.economies_eur, sante=sante_du_mois(impacts), espaces=len(impacts),
        exclus_surface=len(totaux.exclus_surface), exclus_bilan=len(totaux.exclus_bilan),
        couverture_partielle=len(couverture_partielle(impacts, parametres, jours_periode)), au=au,
    )


def _quantieme(jour: date) -> str:
    return "1er" if jour.day == 1 else str(jour.day)


@dataclass(frozen=True)
class _Comparaison:
    """Formulations de la période précédente : mois entier (« en juin 2026 ») ou mêmes jours du mois précédent
    pour le mois en cours (« sur la période du 1er au 7 septembre 2026 »)."""
    sur: str
    que: str
    par_rapport: str


def _comparaison(precedent: ChiffresMois, partielle: bool) -> _Comparaison:
    libelle = libelle_mois(precedent.mois)
    if not partielle or precedent.au is None:
        return _Comparaison(f"en {libelle}", f"qu'en {libelle}", f"par rapport à {libelle}")
    periode = f"la période du 1er au {_quantieme(precedent.au)} {libelle}"
    return _Comparaison(f"sur {periode}", f"que sur {periode}", f"par rapport à {periode}")


def _evolution(actuel: float, precedent: float, comparaison: _Comparaison) -> str:
    variation = variation_pct(actuel, precedent)
    if variation is None:
        return f" (aucun arrosage enregistré {comparaison.sur})" if precedent == 0 and actuel > 0 else ""
    if round(variation) == 0:
        return f" (stable {comparaison.par_rapport})"
    sens = "de plus" if variation > 0 else "de moins"
    return f", soit {_nombre(abs(variation))} % {sens} {comparaison.que}"


def _phrase_economies_non_calculables(actuel: ChiffresMois, parametres: ParametresImpact) -> str:
    if actuel.espaces == 0:
        return "Aucun espace vert n'est enregistré : il n'y a pas d'économies à calculer."
    if actuel.exclus_bilan and not actuel.exclus_surface:
        return ("Économies non calculables : la pratique d'arrosage d'avant GreenGuard n'est pas renseignée et aucun "
                "espace n'a de bilan hydrique calculé sur la période pour l'estimer.")
    if actuel.exclus_surface and not actuel.exclus_bilan:
        return "Économies non calculables : la surface des espaces n'est pas renseignée."
    raison = " ou bilan hydrique" if parametres.reference is None else ""
    return f"Économies non calculables : surface{raison} manquant pour chaque espace."


def phrases_bulletin(actuel: ChiffresMois, precedent: ChiffresMois, parametres: ParametresImpact,
                     arrete_au: date | None) -> list[str]:
    """Phrases en langage clair pour l'élu, dans l'ordre des quatre chiffres clés. arrete_au : mois en cours,
    comparé aux mêmes jours du mois précédent."""
    libelle = libelle_mois(actuel.mois)
    comparaison = _comparaison(precedent, arrete_au is not None)
    phrases = []
    if actuel.eau_consommee_m3 > 0:
        phrases.append(f"En {libelle}, {_nombre(actuel.eau_consommee_m3)} m³ d'eau ont été versés sur les espaces "
                       f"verts{_evolution(actuel.eau_consommee_m3, precedent.eau_consommee_m3, comparaison)}.")
    else:
        phrases.append(f"En {libelle}, aucun arrosage n'a été enregistré.")

    economie = actuel.eau_economisee_m3
    if economie is None:
        phrases.append(_phrase_economies_non_calculables(actuel, parametres))
    else:
        if round(economie) > 0:
            phrase = f"Par rapport à la pratique d'arrosage de référence, {_nombre(economie)} m³ ont été économisés"
            euros = actuel.euros_economises or 0.0
            if round(euros) > 0:
                phrase += f", soit environ {_nombre(euros)} €"
                if not parametres.prix_personnalise:
                    phrase += f" (au prix indicatif de {_prix(parametres.prix_m3_eur)} €/m³)"
            phrases.append(phrase + ".")
        elif round(economie) < 0:
            phrases.append(f"L'arrosage a dépassé la pratique de référence de {_nombre(-economie)} m³.")
        else:
            phrases.append("La consommation est égale à la pratique d'arrosage de référence.")
        exclus = actuel.exclus_surface + actuel.exclus_bilan
        if exclus:
            raison = "surface ou bilan hydrique" if parametres.reference is None else "surface"
            phrases.append(f"Calcul limité à {actuel.espaces - exclus} espace(s) sur {actuel.espaces} : {raison} "
                           "manquant pour les autres.")
        if parametres.reference is None:
            phrases.append("Il s'agit d'une estimation : la pratique d'arrosage d'avant GreenGuard n'est pas encore "
                           "renseignée par la collectivité.")
        if actuel.couverture_partielle:
            phrases.append(f"Estimation partielle : {actuel.couverture_partielle} espace(s) n'ont de bilan hydrique "
                           "que sur une partie de la période ; leurs économies sont sous-estimées.")

    sante = actuel.sante
    if sante.suivis:
        quand = "à ce jour" if arrete_au is not None else "en fin de mois"
        phrases.append(f"{sante.bonne_sante} espace(s) sur {sante.suivis} suivi(s) sont en bonne santé hydrique "
                       f"{quand} ({_nombre(sante.pourcentage)} %).")
    else:
        phrases.append("Aucun espace n'a de bilan hydrique ce mois-ci.")
    if arrete_au is not None:
        phrases.append(f"Mois en cours : chiffres arrêtés au {_quantieme(arrete_au)} {MOIS[arrete_au.month - 1]} "
                       f"{arrete_au.year}, comparés aux mêmes jours de {libelle_mois(precedent.mois)}.")
    return phrases
