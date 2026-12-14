"""Simulateur de conversion (domain/logic/conversion.py) : besoin en eau annuel d'un espace avant et après
conversion vers un couvert plus sobre, en m³ et en euros par an. Lecture seule : rien n'est enregistré."""
from datetime import date, timedelta
from typing import Any

from application.dto.conversion import (
    BesoinAnnuelDTO,
    CouvertDTO,
    Et0ReferenceDTO,
    ScenarioConversionDTO,
    SimulationConversionDTO,
)
from domain.logic.arrosage import efficacite_irrigation
from domain.logic.conversion import (
    COUVERTS,
    JOURS_ANNEE,
    METHODE,
    BesoinAnnuel,
    Couvert,
    et0_annuelle_de_reference,
    et0_annuelle_par_defaut,
    simuler_conversion,
)
from domain.logic.fao56 import COEFFICIENT_PAYSAGER_DEFAUT
from domain.logic.impact import parametres_impact
from domain.logic.secheresse import RESEAU
from domain.ports.bilan_hydrique_repository import IBilanHydriqueRepository


def _arrondi(valeur: float | None, chiffres: int = 1) -> float | None:
    return round(valeur, chiffres) if valeur is not None else None


def _couvert(couvert: Couvert) -> CouvertDTO:
    return CouvertDTO(code=couvert.code, libelle=couvert.libelle, kl=couvert.kl,
                      categorie_wucols=couvert.categorie_wucols)


def _besoin(besoin: BesoinAnnuel) -> BesoinAnnuelDTO:
    return BesoinAnnuelDTO(kl=besoin.kl, mm_par_an=round(besoin.mm, 1), m3_par_an=_arrondi(besoin.m3))


def simulation_conversion_espace(
    espace: Any,
    code_couvert_cible: str,
    bilan_repo: IBilanHydriqueRepository,
    parametres_organisation: dict | None,
    aujourd_hui: date,
) -> SimulationConversionDTO:
    """Espace déjà contrôlé sur l'organisation par l'appelant ; code_couvert_cible validé (clé de COUVERTS)."""
    cible = COUVERTS[code_couvert_cible]
    du = aujourd_hui - timedelta(days=JOURS_ANNEE - 1)
    somme_et0, jours = bilan_repo.cumul_et0(espace.id, du, aujourd_hui)
    et0 = et0_annuelle_de_reference(somme_et0, jours, et0_annuelle_par_defaut(parametres_organisation))
    impact = parametres_impact(parametres_organisation)
    kl_actuel = espace.coefficient_cultural if espace.coefficient_cultural is not None else COEFFICIENT_PAYSAGER_DEFAUT
    efficacite = efficacite_irrigation(espace.type_irrigation)
    source_eau = espace.source_eau or RESEAU
    eau_payante = source_eau == RESEAU

    def simuler(couvert: Couvert):
        return simuler_conversion(espace.nom, kl_actuel, couvert, et0, espace.surface_m2, efficacite,
                                  impact.prix_m3_eur, eau_payante)

    simulation = simuler(cible)
    scenarios = []
    for couvert in sorted(COUVERTS.values(), key=lambda c: -c.kl):
        autre = simuler(couvert)
        scenarios.append(ScenarioConversionDTO(
            couvert=_couvert(couvert), m3_par_an=_arrondi(autre.apres.m3),
            economie_m3_par_an=_arrondi(autre.economie_m3), economie_eur_par_an=_arrondi(autre.economie_eur, 0),
            economie_pct=_arrondi(autre.economie_pct),
        ))
    avertissements = list(simulation.avertissements)
    if eau_payante and not impact.prix_personnalise and simulation.economie_eur is not None:
        avertissements.append("Prix du m³ par défaut (3,50 €) : renseignez le tarif payé par la collectivité dans les "
                              "paramètres de l'impact.")
    return SimulationConversionDTO(
        espace_id=espace.id, nom=espace.nom, surface_m2=espace.surface_m2, couvert_cible=_couvert(cible),
        et0_annuelle=Et0ReferenceDTO(valeur_mm=round(et0.valeur_mm, 1), source=et0.source,
                                     jours_bilans=et0.jours_bilans, du=du, au=aujourd_hui, methode=et0.methode),
        efficacite_arrosage=efficacite, type_irrigation=espace.type_irrigation,
        actuel=_besoin(simulation.actuel), apres_conversion=_besoin(simulation.apres),
        economie_mm_par_an=round(simulation.economie_mm, 1), economie_m3_par_an=_arrondi(simulation.economie_m3),
        economie_eur_par_an=_arrondi(simulation.economie_eur, 0), economie_pct=_arrondi(simulation.economie_pct),
        prix_m3_eur=impact.prix_m3_eur, prix_m3_par_defaut=not impact.prix_personnalise, source_eau=source_eau,
        texte=simulation.texte, scenarios=scenarios, avertissements=avertissements, methode=METHODE,
    )
