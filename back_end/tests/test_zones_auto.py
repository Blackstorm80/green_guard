"""Zones intelligentes automatiques : regroupement, noms, réglages, recalcul, notifications ; changement de niveau
VigiEau notifié par le worker."""
from datetime import UTC, datetime, timedelta

from domain.logic.notifications import NIVEAU_SECHERESSE, ZONES_MODIFIEES, message_changement_niveau
from domain.logic.zones import (
    FIXE,
    SOL,
    SOURCE_EAU,
    EspaceAZoner,
    ReglagesZones,
    classe_besoin_eau,
    comparer_partitions,
    nommer_groupes,
    reglages_zones,
    regrouper_espaces,
)
from domain.models import Notification, ZoneIntelligente
from infrastructure.jobs.mise_a_jour_capteurs import executer_mise_a_jour
from tests.conftest import ajouter_membre, creer_compte, creer_espace

API = "/api/v1"

# Deux quartiers de Lyon à environ 3 km l'un de l'autre, deux espaces voisins (< 300 m) dans chacun
CROIX_ROUSSE = [(45.7790, 4.8270), (45.7805, 4.8290)]
GERLAND = [(45.7330, 4.8320), (45.7345, 4.8335)]


def _e(i, lat, lon, **champs):
    return EspaceAZoner(id=i, latitude=lat, longitude=lon, **champs)


# --- Calculs purs --------------------------------------------------------------------------------------------

def test_reglages_par_defaut_et_valeurs_invalides():
    assert reglages_zones(None) == ReglagesZones()
    r = reglages_zones({"zones": {"mode": "inconnu", "rayon_max_km": "x", "nombre_zones": 99,
                                  "criteres": ["sol", "pirate"], "notifier": False}})
    assert (r.mode, r.rayon_max_km, r.nombre_zones, r.criteres, r.notifier) == ("auto", 1.5, 30, (SOL,), False)


def test_mode_auto_nombre_de_zones_selon_le_rayon():
    espaces = [_e(i, *p) for i, p in enumerate(CROIX_ROUSSE + GERLAND)]
    assert [g.ids for g in regrouper_espaces(espaces, ReglagesZones(criteres=()))] == [[0, 1], [2, 3]]
    # Rayon large (5 km) : tout tient dans une seule zone
    assert len(regrouper_espaces(espaces, ReglagesZones(rayon_max_km=5, criteres=()))) == 1


def test_critere_source_d_eau_separe_des_voisins():
    espaces = [_e(1, *CROIX_ROUSSE[0], source_eau="reseau"), _e(2, *CROIX_ROUSSE[1], source_eau="forage")]
    assert len(regrouper_espaces(espaces, ReglagesZones(criteres=(SOURCE_EAU,)))) == 2
    assert len(regrouper_espaces(espaces, ReglagesZones(criteres=()))) == 1
    # Donnée absente d'un côté : pas de séparation sur une valeur inconnue
    sans_sol = [_e(1, *CROIX_ROUSSE[0], type_sol="Argileux"), _e(2, *CROIX_ROUSSE[1])]
    assert len(regrouper_espaces(sans_sol, ReglagesZones(criteres=(SOL,)))) == 1


def test_mode_fixe_et_cas_limites():
    espaces = [_e(i, *p) for i, p in enumerate(CROIX_ROUSSE + GERLAND)]
    assert len(regrouper_espaces(espaces, ReglagesZones(mode=FIXE, nombre_zones=3, criteres=()))) == 3
    assert len(regrouper_espaces(espaces[:2], ReglagesZones(mode=FIXE, nombre_zones=10))) == 2
    assert regrouper_espaces([], ReglagesZones()) == []
    seul = regrouper_espaces([_e(7, 45.0, 4.0)], ReglagesZones())
    assert seul[0].ids == [7] and seul[0].rayon_km == 0


def test_noms_quartier_ville_et_doublons():
    espaces = [_e(1, *CROIX_ROUSSE[0], ville="Lyon", quartier="Croix-Rousse"), _e(2, *CROIX_ROUSSE[1], ville="Lyon"),
               _e(3, *GERLAND[0], ville="Lyon"), _e(4, *GERLAND[1]), _e(5, 44.0, 4.0)]
    groupes = regrouper_espaces(espaces, ReglagesZones(criteres=()))
    assert nommer_groupes(groupes, espaces) == ["Lyon — Croix-Rousse", "Lyon", "Zone 3"]
    deux_lyon = [_e(1, *CROIX_ROUSSE[0], ville="Lyon"), _e(2, *GERLAND[0], ville="Lyon")]
    assert nommer_groupes(regrouper_espaces(deux_lyon, ReglagesZones()), deux_lyon) == ["Lyon 1", "Lyon 2"]


def test_comparer_partitions():
    assert not comparer_partitions([[1, 2], [3]], [[3], [2, 1]]).change           # mêmes zones, autre ordre
    assert not comparer_partitions([[1, 2]], [[1, 2, 3]]).change                  # espace ajouté dans une zone
    scission = comparer_partitions([[1, 2, 3]], [[1], [2, 3]])
    assert scission.change and scission.espaces_deplaces == 3 and "avant : 1" in scission.message()
    assert comparer_partitions([], [[1]]).change                                  # première zone


def test_besoin_en_eau_et_message_de_niveau():
    assert [classe_besoin_eau(c) for c in (None, 0.3, 0.8, 1.1)] == [None, "faible", "moyen", "fort"]
    assert message_changement_niveau("Square", "vigilance", "crise") == (
        "Square : niveau sécheresse passé de vigilance à crise (restrictions renforcées).")
    assert "allégées" in message_changement_niveau("Square", "alerte", "aucune")


# --- Recalcul automatique et réglages -------------------------------------------------------------------------

def _zones(client, headers):
    return client.get(f"{API}/zones/", headers=headers).json()


def test_zones_recalculees_a_chaque_changement_du_patrimoine(client, db):
    alice = creer_compte(client)
    a = creer_espace(client, alice, nom="A", latitude=CROIX_ROUSSE[0][0], longitude=CROIX_ROUSSE[0][1], ville="Lyon")
    assert a["zone_id"] is not None and [z["nb_espaces"] for z in _zones(client, alice)] == [1]
    b = creer_espace(client, alice, nom="B", latitude=GERLAND[0][0], longitude=GERLAND[0][1])
    assert len(_zones(client, alice)) == 2
    # Déplacé près de A : même zone
    r = client.put(f"{API}/espaces-verts/{b['id']}", headers=alice,
                   json={"latitude": CROIX_ROUSSE[1][0], "longitude": CROIX_ROUSSE[1][1]})
    assert r.json()["zone_id"] == client.get(f"{API}/espaces-verts/{a['id']}", headers=alice).json()["zone_id"]
    assert [z["nb_espaces"] for z in _zones(client, alice)] == [2]
    # Archivé : il sort des zones ; restauré : il y revient
    client.delete(f"{API}/espaces-verts/{b['id']}", headers=alice)
    assert [z["nb_espaces"] for z in _zones(client, alice)] == [1]
    client.post(f"{API}/espaces-verts/{b['id']}/restaurer", headers=alice)
    assert [z["nb_espaces"] for z in _zones(client, alice)] == [2]


def test_reglages_des_zones_et_droits(client, db):
    alice = creer_compte(client)
    tech = ajouter_membre(client, db, alice, "tech@example.com", "technicien")
    for lat, lon in CROIX_ROUSSE + GERLAND:
        creer_espace(client, alice, latitude=lat, longitude=lon)
    lus = client.get(f"{API}/organisations/moi/zones", headers=tech).json()
    assert lus["personnalises"] is False and lus["mode"] == "auto" and len(lus["zones"]) == 2

    reglages = {"mode": "auto", "rayon_max_km": 5, "nombre_zones": 5, "criteres": [], "recalcul_auto": True,
                "notifier": True}
    assert client.put(f"{API}/organisations/moi/zones", headers=tech, json=reglages).status_code == 403
    r = client.put(f"{API}/organisations/moi/zones", headers=alice, json=reglages)
    assert r.status_code == 200 and r.json()["personnalises"] is True and len(r.json()["zones"]) == 1
    assert client.put(f"{API}/organisations/moi/zones", headers=alice,
                      json={**reglages, "criteres": ["pirate"]}).status_code == 422
    assert client.put(f"{API}/organisations/moi/zones", headers=alice,
                      json={**reglages, "rayon_max_km": 0}).status_code == 422
    # PUT /moi ne touche jamais aux réglages des zones
    client.put(f"{API}/organisations/moi", headers=alice, json={"parametres": {"zones": {"mode": "fixe"}}})
    assert client.get(f"{API}/organisations/moi/zones", headers=alice).json()["rayon_max_km"] == 5


def test_recalcul_auto_desactive(client, db):
    alice = creer_compte(client)
    creer_espace(client, alice, latitude=CROIX_ROUSSE[0][0], longitude=CROIX_ROUSSE[0][1])
    client.put(f"{API}/organisations/moi/zones", headers=alice,
               json={"mode": "auto", "rayon_max_km": 1.5, "nombre_zones": 5, "criteres": [], "recalcul_auto": False,
                     "notifier": True})
    creer_espace(client, alice, latitude=GERLAND[0][0], longitude=GERLAND[0][1])
    assert len(_zones(client, alice)) == 1                       # rien de recalculé
    assert client.post(f"{API}/zones/clustering/rebuild", headers=alice).status_code == 201
    assert len(_zones(client, alice)) == 2                       # « Recalculer maintenant »


def test_changement_de_zones_notifie_les_autres_gestionnaires(client, db):
    alice = creer_compte(client)
    gestion = ajouter_membre(client, db, alice, "gestion@example.com", "gestionnaire")
    ajouter_membre(client, db, alice, "tech@example.com", "technicien")
    creer_espace(client, alice, latitude=CROIX_ROUSSE[0][0], longitude=CROIX_ROUSSE[0][1])
    creer_espace(client, gestion, latitude=GERLAND[0][0], longitude=GERLAND[0][1])
    notes = db.query(Notification).filter_by(type=ZONES_MODIFIEES).all()
    destinataires = {n.user.email for n in notes}
    # Création d'Alice : Gestion notifiée ; création de Gestion : Alice notifiée ; jamais l'auteur ni le technicien
    assert destinataires == {"alice@example.com", "gestion@example.com"}
    assert all(n.espace_id is None for n in notes)
    # Espace ajouté dans une zone existante : pas de changement, pas de notification
    avant = db.query(Notification).filter_by(type=ZONES_MODIFIEES).count()
    creer_espace(client, alice, latitude=CROIX_ROUSSE[1][0], longitude=CROIX_ROUSSE[1][1])
    assert db.query(Notification).filter_by(type=ZONES_MODIFIEES).count() == avant


def test_zones_isolees_par_organisation(client, db):
    alice = creer_compte(client)
    bob = creer_compte(client, "bob@example.com")
    creer_espace(client, alice)
    assert _zones(client, bob) == [] and client.get(f"{API}/organisations/moi/zones", headers=bob).json()["zones"] == []
    assert db.query(ZoneIntelligente).count() == 1


# --- Worker : niveau VigiEau changé ---------------------------------------------------------------------------

def test_changement_de_niveau_vigieau_notifie(client, db, meteo, vigieau):
    alice = creer_compte(client)
    espace = creer_espace(client, alice, nom="Square Gare")
    jour1 = datetime.now(UTC).replace(hour=10, minute=0, second=0, microsecond=0)
    vigieau.niveau = "vigilance"
    executer_mise_a_jour(db, meteo_service=meteo, maintenant=jour1, vigieau_service=vigieau)
    assert db.query(Notification).filter_by(type=NIVEAU_SECHERESSE).count() == 0     # premier relevé

    vigieau.niveau = "alerte_renforcee"
    executer_mise_a_jour(db, meteo_service=meteo, maintenant=jour1 + timedelta(days=1), vigieau_service=vigieau)
    executer_mise_a_jour(db, meteo_service=meteo, maintenant=jour1 + timedelta(days=1, hours=1),
                         vigieau_service=vigieau)
    notes = db.query(Notification).filter_by(type=NIVEAU_SECHERESSE).all()
    assert len(notes) == 1 and notes[0].espace_id == espace["id"]                    # une fois par jour
    assert notes[0].message == ("Square Gare : niveau sécheresse passé de vigilance à alerte renforcée "
                                "(restrictions renforcées).")
    # Niveau inchangé le lendemain : rien
    executer_mise_a_jour(db, meteo_service=meteo, maintenant=jour1 + timedelta(days=2), vigieau_service=vigieau)
    assert db.query(Notification).filter_by(type=NIVEAU_SECHERESSE).count() == 1
