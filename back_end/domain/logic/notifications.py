"""Alertes actionnables : action proposée, zone de regroupement et report de 24 h. Calculs purs.

Action proposée pour une alerte rattachée à un espace :
- « planifier_arrosage » : alerte d'arrosage (stress critique, arrosage à prévoir) émise aujourd'hui, pour un membre
  qui peut intervenir, sur un espace où l'arrosage n'est pas interdit toute la journée (arrêté sécheresse) et
  sans arrosage déjà planifié ou en cours (un collègue l'a peut-être déjà planifié depuis sa propre alerte) ;
- « voir » sinon (ouvrir le carnet de l'espace).
Une alerte sans espace (information générale) ne propose aucune action (None).
Une alerte d'un jour passé ne propose plus de planifier : le worker réémet chaque jour celles qui restent utiles.
"""
from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta, tzinfo

from domain.logic.prevision import formater_jour
from domain.logic.secheresse import LIBELLES_NIVEAU, RANG_NIVEAU

PLANIFIER_ARROSAGE = "planifier_arrosage"
VOIR = "voir"
ACTIONS = (PLANIFIER_ARROSAGE, VOIR)

STRESS_HYDRIQUE = "stress_hydrique"
ARROSAGE_A_PREVOIR = "arrosage_a_prevoir"
TYPES_ARROSAGE = (STRESS_HYDRIQUE, ARROSAGE_A_PREVOIR)
# Informations du recalcul automatique : découpage des zones modifié, niveau sécheresse d'un espace changé
ZONES_MODIFIEES = "zones_modifiees"
NIVEAU_SECHERESSE = "niveau_secheresse"

DUREE_REPORT = timedelta(hours=24)
# Heure de début d'un arrosage planifié depuis une alerte (heure locale) : tôt le matin, l'évaporation est
# la plus faible et l'heure tombe hors des plages interdites des arrêtés sécheresse (11 h–18 h en alerte)
HEURE_ARROSAGE_PLANIFIE = 6


def action_possible(type_alerte: str, espace_id: int | None, emise_aujourd_hui: bool, peut_intervenir: bool,
                    interdit_toute_la_journee: bool, arrosage_en_attente: bool) -> str | None:
    if espace_id is None:
        return None
    if (type_alerte in TYPES_ARROSAGE and emise_aujourd_hui and peut_intervenir and not interdit_toute_la_journee
            and not arrosage_en_attente):
        return PLANIFIER_ARROSAGE
    return VOIR


def libelle_zone(zone_saisie: str | None, zones_intelligentes: Sequence[str]) -> str | None:
    """Zone de regroupement d'une alerte : la zone saisie sur l'espace, sinon sa zone intelligente."""
    texte = (zone_saisie or "").strip()
    if texte:
        return texte
    return zones_intelligentes[0] if zones_intelligentes else None


def fin_du_report(maintenant: datetime) -> datetime:
    return maintenant + DUREE_REPORT


def debut_arrosage_planifie(date_limite: date, fuseau: tzinfo, maintenant: datetime) -> datetime | None:
    """Début prévu : la date limite à HEURE_ARROSAGE_PLANIFIE heures (heure locale), en UTC ; None si cet instant
    est passé (arrosage « dans la journée », contrôlé sur toute la journée par le mode sécheresse)."""
    debut = datetime.combine(date_limite, time(HEURE_ARROSAGE_PLANIFIE), tzinfo=fuseau)
    return debut.astimezone(UTC) if debut > maintenant else None


def description_arrosage_planifie(date_limite: date, aujourd_hui: date, conseil_dose: str | None,
                                  plage_a_eviter: str | None) -> str:
    """« Planifié depuis l'alerte : arroser au plus tard aujourd'hui. Pour remplir la réserve : … »."""
    quand = "aujourd'hui" if date_limite <= aujourd_hui else f"le {formater_jour(date_limite)}"
    texte = f"Planifié depuis l'alerte : arroser au plus tard {quand}."
    if conseil_dose:
        texte += f" {conseil_dose}"
    else:
        texte += " Dose inconnue (surface ou bilan manquant) : volume à préciser."
    if plage_a_eviter:
        texte += f" Arroser hors {plage_a_eviter} (arrêté sécheresse)."
    return texte


def en_utc(moment: datetime) -> datetime:
    """Instant avec fuseau : SQLite renvoie les instants sans fuseau (enregistrés en UTC)."""
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def message_changement_niveau(nom_espace: str, avant: str, apres: str) -> str:
    """« Square Gare : niveau sécheresse passé de vigilance à alerte renforcée (restrictions renforcées). »"""
    renforcees = RANG_NIVEAU.get(apres, 0) > RANG_NIVEAU.get(avant, 0)
    sens = "restrictions renforcées" if renforcees else "restrictions allégées"
    return (f"{nom_espace} : niveau sécheresse passé de {LIBELLES_NIVEAU.get(avant, avant)} à "
            f"{LIBELLES_NIVEAU.get(apres, apres)} ({sens}).")
