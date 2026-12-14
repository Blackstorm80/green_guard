"""Zones intelligentes : recalcul (manuel ou automatique), notification des changements, santé moyenne.

Le recalcul automatique suit chaque changement du patrimoine (espace ajouté, modifié, archivé, restauré ou
supprimé) et chaque changement des réglages ; il ne fait jamais échouer l'action qui l'a déclenché. Les
gestionnaires et administrateurs actifs sont notifiés quand le découpage change (sauf l'auteur de l'action, qui le
voit à l'écran), si les réglages le prévoient.
"""
import logging
from dataclasses import dataclass

from sqlalchemy.orm import Session

from domain.logic.droits import ROLES_GESTION
from domain.logic.notifications import ZONES_MODIFIEES
from domain.logic.zones import (
    ChangementZones,
    EspaceAZoner,
    ReglagesZones,
    comparer_partitions,
    nommer_groupes,
    reglages_zones,
    regrouper_espaces,
)
from domain.models import ESPACE_ACTIF, EspaceVert, Notification, Organisation, User, ZoneIntelligente
from infrastructure.services.capteur_hybrid_service import CapteurHybridService

logger = logging.getLogger(__name__)


@dataclass
class ResultatZones:
    zones: list[ZoneIntelligente]
    changement: ChangementZones


def _sante_moyenne(espaces: list[EspaceVert], sante_par_espace: dict[int, float | None]) -> float | None:
    scores = [s for e in espaces if (s := sante_par_espace.get(e.id)) is not None]
    return round(sum(scores) / len(scores), 1) if scores else None


def _a_zoner(espace: EspaceVert) -> EspaceAZoner:
    return EspaceAZoner(
        id=espace.id, latitude=espace.latitude, longitude=espace.longitude, ville=espace.ville,
        quartier=espace.zone, source_eau=espace.source_eau, type_sol=espace.type_sol,
        exposition=espace.exposition, coefficient_cultural=espace.coefficient_cultural,
    )


def _reglages(db: Session, organisation_id: int) -> ReglagesZones:
    organisation = db.get(Organisation, organisation_id)
    return reglages_zones(organisation.parametres if organisation else None)


def reconstruire_zones(db: Session, organisation_id: int, reglages: ReglagesZones | None = None) -> ResultatZones:
    """Remplace les zones de l'organisation par un nouveau regroupement de ses espaces actifs (aucune zone sans
    espace). Valide la transaction."""
    reglages = reglages or _reglages(db, organisation_id)
    espaces = (
        db.query(EspaceVert).filter(EspaceVert.organisation_id == organisation_id, ESPACE_ACTIF)
        .order_by(EspaceVert.id).all()
    )
    anciennes = db.query(ZoneIntelligente).filter(ZoneIntelligente.organisation_id == organisation_id).all()
    avant = [[e.id for e in z.espaces] for z in anciennes]

    a_zoner = [_a_zoner(e) for e in espaces]
    groupes = regrouper_espaces(a_zoner, reglages)
    noms = nommer_groupes(groupes, a_zoner)
    sante_par_espace = {}
    if espaces:
        lectures = CapteurHybridService(db).lectures_actuelles(espaces)   # 2 requêtes pour tous les espaces
        sante_par_espace = {lecture.espace_id: lecture.sante_percent for lecture in lectures}

    for zone in anciennes:
        db.delete(zone)
    db.flush()
    par_id = {e.id: e for e in espaces}
    zones = []
    for nom, groupe in zip(noms, groupes, strict=True):
        membres = [par_id[i] for i in groupe.ids]
        zone = ZoneIntelligente(
            nom=nom, organisation_id=organisation_id, granularite=reglages.mode,
            centroid_lat=groupe.centroid_lat, centroid_lon=groupe.centroid_lon, rayon_km=groupe.rayon_km,
            sante_moyenne=_sante_moyenne(membres, sante_par_espace), nb_espaces=len(membres),
        )
        zone.espaces = membres
        db.add(zone)
        zones.append(zone)
    db.commit()
    return ResultatZones(zones, comparer_partitions(avant, [g.ids for g in groupes]))


def _notifier_changement(db: Session, organisation_id: int, changement: ChangementZones,
                         auteur_id: int | None) -> int:
    destinataires = [
        id_ for (id_,) in db.query(User.id).filter(
            User.organisation_id == organisation_id, User.is_active.is_(True), User.role.in_(ROLES_GESTION))
        if id_ != auteur_id
    ]
    db.add_all(Notification(user_id=user_id, type=ZONES_MODIFIEES, message=changement.message())
               for user_id in destinataires)
    db.commit()
    return len(destinataires)


def recalculer_si_automatique(db: Session, organisation_id: int, auteur_id: int | None = None,
                              forcer: bool = False) -> ResultatZones | None:
    """Recalcul après un changement du patrimoine (ou des réglages, `forcer`). Aucune exception ne remonte : une
    panne du regroupement est journalisée et l'action qui l'a déclenché reste réussie. None si le recalcul
    automatique est désactivé (et non forcé) ou a échoué."""
    try:
        reglages = _reglages(db, organisation_id)
        if not (reglages.recalcul_auto or forcer):
            return None
        resultat = reconstruire_zones(db, organisation_id, reglages)
        if resultat.changement.change and reglages.notifier:
            _notifier_changement(db, organisation_id, resultat.changement, auteur_id)
        return resultat
    except Exception:
        db.rollback()
        logger.exception("Recalcul automatique des zones impossible (organisation %s).", organisation_id)
        return None


def rafraichir_sante_des_zones(db: Session, organisation_id: int) -> None:
    """Santé moyenne des zones mise à jour après les bilans (sans changer le découpage). Ne valide pas."""
    zones = db.query(ZoneIntelligente).filter(ZoneIntelligente.organisation_id == organisation_id).all()
    espaces = [e for z in zones for e in z.espaces]
    if not espaces:
        return
    lectures = CapteurHybridService(db).lectures_actuelles(espaces)
    sante = {lecture.espace_id: lecture.sante_percent for lecture in lectures}
    for zone in zones:
        zone.sante_moyenne = _sante_moyenne(list(zone.espaces), sante)
