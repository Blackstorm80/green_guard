"""Comptabilité de l'eau et rapport d'impact de l'organisation : synthèse et détail par espace sur une période,
bulletin mensuel pour l'élu (quatre chiffres clés, phrases en langage clair, comparaison au mois précédent).

Calculs dans domain/logic/impact.py ; ici : lecture des espaces, des bilans et des arrosages de la période.
"""
from collections import defaultdict
from datetime import date, timedelta, tzinfo

from application.dto.impact import (
    BulletinDTO,
    ChiffreBulletinDTO,
    ChiffreDTO,
    CorrectionClimatDTO,
    ImpactEspaceDTO,
    ParametresImpactDTO,
    RapportImpactDTO,
    SanteBulletinDTO,
    SyntheseImpactDTO,
)
from application.use_cases.generer_bilans_hydriques_journaliers import bornes_du_jour, jour_metier
from domain.logic.arrosage import efficacite_irrigation
from domain.logic.impact import (
    CALCUL,
    MESURE,
    METHODE_REEL,
    METHODE_SANTE,
    Chiffre,
    DonneesEspace,
    ImpactEspace,
    ParametresImpact,
    SyntheseImpact,
    bornes_du_mois,
    chiffres_du_mois,
    impacts_periode,
    jours_en_saison,
    libelle_mois,
    methode_economies,
    methode_euros,
    parametres_en_dict,
    periode_de_comparaison,
    phrases_bulletin,
    synthese_impact,
    variation_pct,
)
from domain.models import EspaceVert
from domain.ports.action_irrigation_repository import IActionIrrigationRepository
from domain.ports.bilan_hydrique_repository import IBilanHydriqueRepository


def _arrondi(valeur: float | None, decimales: int = 1) -> float | None:
    return None if valeur is None else round(valeur, decimales)


def _impacts(espaces: list[EspaceVert], bilan_repo: IBilanHydriqueRepository,
             action_repo: IActionIrrigationRepository, organisation_id: int, parametres: ParametresImpact,
             du: date, au: date, fuseau: tzinfo) -> list[ImpactEspace]:
    jours_par_espace = defaultdict(list)
    for espace_id, jour in bilan_repo.lister_periode_organisation(organisation_id, du, au):
        jours_par_espace[espace_id].append(jour)
    debut, _ = bornes_du_jour(du, fuseau)
    fin, _ = bornes_du_jour(au + timedelta(days=1), fuseau)
    # Litres par espace et par jour métier : le taux de couverture ne compte que l'eau des jours ayant un bilan
    volumes = defaultdict(lambda: defaultdict(float))
    arrosages = defaultdict(int)
    for espace_id, horodatage, litres in action_repo.apports_organisation(organisation_id, debut, fin):
        volumes[espace_id][jour_metier(horodatage, fuseau)] += litres
        arrosages[espace_id] += 1
    donnees = [
        DonneesEspace(
            espace_id=e.id, nom=e.nom, surface_m2=e.surface_m2, efficacite=efficacite_irrigation(e.type_irrigation),
            source_eau=e.source_eau, jours=tuple(jours_par_espace.get(e.id, ())),
            volumes_par_jour_l=dict(volumes.get(e.id, {})), arrosages=arrosages.get(e.id, 0),
        )
        for e in espaces
    ]
    return impacts_periode(donnees, parametres, du, au)


def _chiffre(chiffre: Chiffre, decimales: int = 1) -> ChiffreDTO:
    return ChiffreDTO(valeur=_arrondi(chiffre.valeur, decimales), unite=chiffre.unite, methode=chiffre.methode,
                      fiabilite=chiffre.fiabilite)


def _synthese(synthese: SyntheseImpact) -> SyntheseImpactDTO:
    climat = synthese.correction_climat
    return SyntheseImpactDTO(
        besoin_theorique=_chiffre(synthese.besoin_theorique),
        volume_recommande=_chiffre(synthese.volume_recommande),
        volume_reel=_chiffre(synthese.volume_reel),
        volume_reference=_chiffre(synthese.volume_reference),
        volume_reel_compare=_chiffre(synthese.volume_reel_compare),
        economies_m3=_chiffre(synthese.economies_m3),
        economies_eur=_chiffre(synthese.economies_eur, 0),
        volume_reel_jours_bilan=_chiffre(synthese.volume_reel_jours_bilan),
        taux_couverture=_chiffre(synthese.taux_couverture),
        correction_climat=CorrectionClimatDTO(
            rapport_reel_besoin=_arrondi(climat.rapport_reel_besoin, 3),
            rapport_reference_besoin=_arrondi(climat.rapport_reference_besoin, 3),
            economie_pct=_arrondi(climat.economie_pct), methode=climat.methode, fiabilite=climat.fiabilite,
            climat_neutralise=climat.climat_neutralise),
        energie_rafraichissement=_chiffre(synthese.energie_rafraichissement, 0),
        carbone=_chiffre(synthese.carbone),
    )


def _espace(impact: ImpactEspace) -> ImpactEspaceDTO:
    return ImpactEspaceDTO(
        espace_id=impact.espace_id, nom=impact.nom, surface_m2=impact.surface_m2, source_eau=impact.source_eau,
        jours_avec_bilan=impact.jours_avec_bilan, arrosages=impact.arrosages, besoin_mm=_arrondi(impact.besoin_mm),
        besoin_m3=_arrondi(impact.besoin_m3, 2), volume_recommande_m3=_arrondi(impact.recommande_m3, 2),
        volume_reel_m3=round(impact.reel_m3, 2), volume_reel_jours_bilan_m3=round(impact.reel_jours_bilan_m3, 2),
        volume_reference_m3=_arrondi(impact.reference_m3, 2),
        economies_m3=_arrondi(impact.economies_m3, 2), economies_eur=_arrondi(impact.economies_eur, 0),
        taux_couverture_pct=_arrondi(impact.taux_couverture_pct),
        energie_rafraichissement_kwh=_arrondi(impact.energie_kwh, 0), carbone_kg_co2=round(impact.co2_kg, 1),
        dernier_statut=impact.dernier_statut,
    )


def rapport_impact(espaces: list[EspaceVert], bilan_repo: IBilanHydriqueRepository,
                   action_repo: IActionIrrigationRepository, organisation_id: int, parametres: ParametresImpact,
                   du: date, au: date, fuseau: tzinfo) -> RapportImpactDTO:
    """Synthèse de l'organisation et détail par espace, du..au inclus (dates déjà validées par l'appelant)."""
    impacts = _impacts(espaces, bilan_repo, action_repo, organisation_id, parametres, du, au, fuseau)
    jours = (au - du).days + 1
    synthese = synthese_impact(impacts, parametres, jours)
    return RapportImpactDTO(
        du=du, au=au, jours=jours,
        jours_en_saison=jours_en_saison(du, au, parametres.mois_debut_saison, parametres.mois_fin_saison),
        parametres=ParametresImpactDTO(**parametres_en_dict(parametres)),
        reference_estimee=synthese.reference_estimee, synthese=_synthese(synthese),
        espaces=[_espace(i) for i in impacts], avertissements=synthese.avertissements,
    )


def _chiffre_bulletin(valeur: float | None, precedent: float | None, unite: str, methode: str, fiabilite: str,
                      decimales: int = 1) -> ChiffreBulletinDTO:
    return ChiffreBulletinDTO(valeur=_arrondi(valeur, decimales), unite=unite,
                              mois_precedent=_arrondi(precedent, decimales),
                              variation_pct=_arrondi(variation_pct(valeur, precedent)), methode=methode,
                              fiabilite=fiabilite)


def bulletin_mensuel(espaces: list[EspaceVert], bilan_repo: IBilanHydriqueRepository,
                     action_repo: IActionIrrigationRepository, organisation_id: int, parametres: ParametresImpact,
                     mois: date, aujourd_hui: date, fuseau: tzinfo) -> BulletinDTO:
    """Bulletin du mois (premier jour du mois, non futur : validé par l'appelant) comparé au mois précédent ; le
    mois en cours, arrêté à aujourd'hui, est comparé aux mêmes jours du mois précédent."""
    du, au, en_cours = bornes_du_mois(mois, aujourd_hui)
    du_avant, au_avant = periode_de_comparaison(du, au, en_cours)

    def chiffres(debut: date, fin: date):
        impacts = _impacts(espaces, bilan_repo, action_repo, organisation_id, parametres, debut, fin, fuseau)
        return chiffres_du_mois(debut, fin, impacts, parametres, (fin - debut).days + 1)

    actuel, avant = chiffres(du, au), chiffres(du_avant, au_avant)
    synthese = synthese_impact([], parametres)   # fiabilités, identiques à celles du rapport
    sante = actuel.sante
    return BulletinDTO(
        mois=f"{du:%Y-%m}", libelle=libelle_mois(du), du=du, au=au, mois_en_cours=en_cours,
        mois_precedent=f"{du_avant:%Y-%m}", precedent_du=du_avant, precedent_au=au_avant,
        eau_consommee=_chiffre_bulletin(actuel.eau_consommee_m3, avant.eau_consommee_m3, "m³", METHODE_REEL, MESURE),
        eau_economisee=_chiffre_bulletin(actuel.eau_economisee_m3, avant.eau_economisee_m3, "m³",
                                         methode_economies(parametres), synthese.economies_m3.fiabilite),
        euros_economises=_chiffre_bulletin(actuel.euros_economises, avant.euros_economises, "€",
                                           methode_euros(parametres), synthese.economies_eur.fiabilite, 0),
        espaces_bonne_sante=SanteBulletinDTO(
            valeur=sante.bonne_sante, unite="espaces", mois_precedent=avant.sante.bonne_sante,
            variation_pct=_arrondi(variation_pct(sante.bonne_sante, avant.sante.bonne_sante)),
            methode=METHODE_SANTE, fiabilite=CALCUL, espaces_suivis=sante.suivis,
            pourcentage=_arrondi(sante.pourcentage)),
        phrases=phrases_bulletin(actuel, avant, parametres, au if en_cours else None),
        reference_estimee=parametres.reference is None,
    )
