"""Tournée d'arrosage du jour (domain/logic/tournees.py) : quels espaces arroser, combien, dans quel ordre.

Arrêts retenus : espaces de l'organisation dont la réserve est critique, ou dont la prévision à 7 jours, corrigée
par le mode sécheresse, conclut « arroser » (échéance aujourd'hui ou demain). Un espace sous interdiction totale
d'arrosage est écarté avec son motif ; sous plage interdite (alerte), il reste dans la tournée avec la plage à
éviter. Dose : retour à la capacité au champ à la fin de la journée (projection du jour), sinon dose du dernier
bilan si la prévision manque.
"""
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, tzinfo

from application.dto.tournees import (
    ArretTourneeDTO,
    ArrosageFaitDTO,
    EspaceExcluDTO,
    PointDTO,
    RotationDTO,
    TourneeDTO,
)
from application.use_cases.canicule import episode_dto, sensibilite_de
from application.use_cases.prevision import lire_meteo_prevue, previsions_des_lectures, vigilances_canicule
from application.use_cases.secheresse import date_plantation, evaluer_espace
from domain.logic.arrosage import DoseRecommandee, dose_recommandee
from domain.logic.canicule import SEUIL_CANICULE_DEFAUT_C, est_sensible, libelle_sensibilite, prioritaire_canicule
from domain.logic.fao56 import CRITIQUE
from domain.logic.prevision import ARROSER, Prevision
from domain.logic.secheresse import (
    INCONNU,
    LIBELLES_PRIORITE,
    EvaluationArrosage,
    ReglesSecheresse,
    appliquer_restriction,
    priorite_secheresse,
)
from domain.logic.tournees import (
    A_FAIRE_AUJOURD_HUI,
    A_FAIRE_PLUS_TARD,
    CRITIQUE_AUJOURD_HUI,
    LIBELLES_CRITICITE,
    ArretCandidat,
    ParametresTournee,
    planifier_tournee,
)
from domain.models import RestrictionSecheresse
from domain.ports.capteurs import EspaceIdentifie, ICapteurService, LectureCapteur
from domain.ports.intervention_repository import ArrosageRealise
from domain.ports.meteo import IMeteoService

METHODE = ("Arrêts : espaces critiques ou à arroser selon la prévision à 7 jours, hors interdiction sécheresse. "
           "Priorité : en vigilance canicule (température maximale prévue au seuil de l'organisation d'ici "
           "après-demain), espaces fréquentés par un public sensible (école, crèche, EHPAD, hôpital) ; puis jeunes "
           "plantations, arbres, massifs, puis le reste ; à priorité égale, le plus critique. "
           "Les arrêts remplissent la citerne dans l'ordre de priorité (une rotation par plein), puis chaque "
           "rotation suit l'heuristique du plus proche voisin depuis le dépôt (sinon depuis son arrêt le plus "
           "prioritaire). Distances à vol d'oiseau, indicatives.")
MOTIF_CRITIQUE = "Réserve critique : arroser aujourd'hui."


def _dose_du_jour(espace: EspaceIdentifie, lecture: LectureCapteur, prevision: Prevision | None,
                  aujourd_hui: date) -> DoseRecommandee | None:
    if prevision is not None and lecture.etat_hydrique is not None:
        jour = next((j for j in prevision.jours if j.jour == aujourd_hui), None)
        if jour is not None:
            return dose_recommandee(jour.epuisement_fin_mm, lecture.etat_hydrique.taw_mm,
                                    getattr(espace, "surface_m2", None), getattr(espace, "type_irrigation", None),
                                    getattr(espace, "debit_arrosage_l_min", None))
    return lecture.dose_recommandee


def _arrondi(valeur: float | None, chiffres: int = 1) -> float | None:
    return round(valeur, chiffres) if valeur is not None else None


def tournee_du_jour(
    espaces: Sequence[EspaceIdentifie],
    capteur_service: ICapteurService,
    meteo_service: IMeteoService,
    regles: ReglesSecheresse,
    restrictions: Mapping[int, RestrictionSecheresse],
    parametres: ParametresTournee,
    arrosages_du_jour: Sequence[ArrosageRealise],
    fuseau: tzinfo,
    maintenant: datetime | None = None,
    seuil_canicule_c: float = SEUIL_CANICULE_DEFAUT_C,
) -> TourneeDTO:
    """Tournée des espaces fournis (déjà filtrés sur l'organisation par l'appelant)."""
    aujourd_hui = (maintenant or datetime.now(UTC)).astimezone(fuseau).date()
    lectures = capteur_service.lectures_actuelles(espaces)
    par_id = {e.id: e for e in espaces}
    a_lire = [par_id[l.espace_id] for l in lectures
              if l.etat_hydrique is not None or est_sensible(sensibilite_de(par_id[l.espace_id]))]
    meteo_prevue = lire_meteo_prevue(a_lire, meteo_service)
    previsions = previsions_des_lectures(espaces, lectures, meteo_service, aujourd_hui, meteo_prevue)
    vigilances = vigilances_canicule(meteo_prevue, aujourd_hui, seuil_canicule_c)
    deja_arrose: dict[int, float] = {}
    for arrosage in arrosages_du_jour:
        deja_arrose[arrosage.espace_id] = deja_arrose.get(arrosage.espace_id, 0.0) + (arrosage.volume_l or 0.0)

    candidats: list[ArretCandidat] = []
    details: dict[int, dict] = {}
    exclus: list[EspaceExcluDTO] = []
    sans_prevision = inconnus = 0
    for lecture in lectures:
        espace = par_id[lecture.espace_id]
        prevision = previsions.get(espace.id)
        if prevision is None and lecture.etat_hydrique is not None:
            sans_prevision += 1
        evaluation: EvaluationArrosage = evaluer_espace(espace, restrictions.get(espace.id), regles, aujourd_hui)
        decision = appliquer_restriction(prevision.decision, evaluation, aujourd_hui) if prevision else None
        critique = lecture.statut == CRITIQUE
        a_arroser = decision is not None and decision.code == ARROSER
        if not critique and (prevision is None or prevision.decision.code != ARROSER):
            continue
        if evaluation.interdit_toute_la_journee:
            exclus.append(EspaceExcluDTO(espace_id=espace.id, nom=espace.nom, motif=evaluation.motif))
            continue
        if critique:
            criticite = CRITIQUE_AUJOURD_HUI
        elif decision.date_limite is not None and decision.date_limite <= aujourd_hui:
            criticite = A_FAIRE_AUJOURD_HUI
        else:
            criticite = A_FAIRE_PLUS_TARD
        dose = _dose_du_jour(espace, lecture, prevision, aujourd_hui)
        vigilance = vigilances.get(espace.id)
        canicule = prioritaire_canicule(sensibilite_de(espace), vigilance)
        priorite = priorite_secheresse(getattr(espace, "type_espace", None), date_plantation(espace), aujourd_hui,
                                       regles, prioritaire_canicule=canicule)
        inconnus += evaluation.niveau == INCONNU
        candidats.append(ArretCandidat(
            espace_id=espace.id, latitude=espace.latitude, longitude=espace.longitude,
            litres=dose.litres if dose else None, priorite=priorite, criticite=criticite,
            reserve_percent=lecture.reserve_percent,
        ))
        details[espace.id] = {
            "espace": espace, "lecture": lecture, "dose": dose, "evaluation": evaluation, "priorite": priorite,
            "canicule": canicule, "vigilance": vigilance,
            "motif": decision.texte if a_arroser else MOTIF_CRITIQUE,
            "date_limite": decision.date_limite if a_arroser else aujourd_hui,
        }

    plan = planifier_tournee(candidats, parametres.depot, parametres.capacite_citerne_l)
    rotations = []
    avertissements = []
    for rotation in plan.rotations:
        arrets = []
        for planifie in rotation.arrets:
            detail = details[planifie.arret.espace_id]
            espace, dose, evaluation = detail["espace"], detail["dose"], detail["evaluation"]
            arrets.append(ArretTourneeDTO(
                ordre=planifie.ordre, rotation=rotation.numero, espace_id=espace.id, nom=espace.nom,
                ville=getattr(espace, "ville", None), latitude=espace.latitude, longitude=espace.longitude,
                litres=dose.litres if dose else None, mm=dose.mm if dose else None,
                minutes=dose.minutes if dose else None, statut_hydrique=detail["lecture"].statut,
                motif=detail["motif"], date_limite=detail["date_limite"], criticite=planifie.arret.criticite,
                criticite_libelle=LIBELLES_CRITICITE[planifie.arret.criticite],
                priorite_secheresse=detail["priorite"], priorite_libelle=LIBELLES_PRIORITE[detail["priorite"]],
                niveau_secheresse=evaluation.niveau, plage_interdite=evaluation.plage_interdite,
                derogation=evaluation.derogation,
                distance_depuis_precedent_km=round(planifie.distance_depuis_precedent_km, 2),
                depasse_citerne=planifie.depasse_citerne, pleins_necessaires=planifie.pleins_necessaires,
                deja_arrose_aujourd_hui_l=_arrondi(deja_arrose.get(espace.id)),
                sensibilite=sensibilite_de(espace), sensibilite_libelle=libelle_sensibilite(sensibilite_de(espace)),
                prioritaire_canicule=detail["canicule"],
                temperature_max_c=_arrondi(detail["vigilance"].temperature_max_c) if detail["vigilance"] else None,
            ))
            if planifie.depasse_citerne:
                avertissements.append(f"« {espace.nom} » demande {dose.litres:.0f} L, plus que la citerne : "
                                      f"{planifie.pleins_necessaires} pleins.")
        rotations.append(RotationDTO(
            numero=rotation.numero, depart=PointDTO(latitude=rotation.depart.latitude,
                                                    longitude=rotation.depart.longitude),
            volume_l=round(rotation.volume_l), distance_km=round(rotation.distance_km, 2),
            retour_depot_km=_arrondi(rotation.retour_depot_km, 2), arrets=arrets,
        ))

    if plan.arrets_sans_volume:
        avertissements.append(f"{plan.arrets_sans_volume} arrêt(s) sans volume : surface non renseignée (litres "
                              "inconnus, non comptés dans le volume total).")
    servis_canicule = sum(1 for d in details.values() if d["canicule"])
    if servis_canicule:
        avertissements.append(f"Épisode de chaleur prévu : {servis_canicule} arrêt(s) fréquenté(s) par un public "
                              "sensible servi(s) en premier.")
    if meteo_prevue.indisponible and any(est_sensible(sensibilite_de(e)) for e in espaces):
        avertissements.append("Prévision de chaleur indisponible : les priorités canicule ne sont pas évaluées.")
    if sans_prevision:
        avertissements.append(f"Prévision indisponible pour {sans_prevision} espace(s) : seuls ceux déjà critiques "
                              "figurent dans la tournée.")
    if inconnus:
        avertissements.append(f"Niveau VigiEau inconnu pour {inconnus} arrêt(s) : vérifiez l'arrêté sécheresse en "
                              "vigueur avant d'arroser.")
    if parametres.depot is None and rotations:
        avertissements.append("Aucun dépôt renseigné (paramètres depot_lat et depot_lon de l'organisation) : chaque "
                              "rotation part de son arrêt le plus prioritaire.")

    return TourneeDTO(
        date=aujourd_hui,
        depart=PointDTO(latitude=parametres.depot.latitude, longitude=parametres.depot.longitude)
        if parametres.depot else None,
        source_depart="depot" if parametres.depot else "premier_arret",
        capacite_citerne_l=parametres.capacite_citerne_l,
        nb_arrets=len(candidats),
        volume_total_l=round(plan.volume_total_l),
        distance_totale_km=round(plan.distance_totale_km, 2),
        rotations=rotations,
        exclus=sorted(exclus, key=lambda e: (e.nom.lower(), e.espace_id)),
        faits=[ArrosageFaitDTO(intervention_id=a.intervention_id, espace_id=a.espace_id,
                               nom=par_id[a.espace_id].nom,
                               volume_l=a.volume_l, realisee_le=a.realisee_le) for a in arrosages_du_jour],
        avertissements=avertissements,
        methode=METHODE,
        canicule=episode_dto(espaces, vigilances, aujourd_hui, {l.espace_id: l.statut for l in lectures}),
    )
