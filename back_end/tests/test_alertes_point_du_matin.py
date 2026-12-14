"""Alertes actionnables (planifier, reporter 24 h, tout marquer lu, regroupement par zone) et point du matin par
e-mail (préférence, envoi quotidien avec SMTP simulé, désabonnement par lien signé). Aucun appel réseau."""
import os
import smtplib
import tempfile
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta

import pytest
from sqlalchemy import create_engine, inspect, text

from alembic import command
from api.v1.endpoints.notifications import limiteur_desabonnement
from config import settings
from domain.logic.fao56 import VERSION_MODELE
from domain.logic.notifications import (
    PLANIFIER_ARROSAGE,
    VOIR,
    action_possible,
    debut_arrosage_planifie,
    description_arrosage_planifie,
    libelle_zone,
)
from domain.logic.point_du_matin import (
    ARRETS_AFFICHES_MAX,
    ArretDuMatin,
    EspaceInterdit,
    PointDuMatin,
    plage_lisible,
    rediger_point_du_matin,
)
from domain.models import BilanHydriqueJournalier, EspaceVert, Intervention, Notification, User, ZoneIntelligente
from domain.ports.courriel import ICourrielService
from infrastructure.jobs import planification
from infrastructure.jobs.mise_a_jour_capteurs import executer_mise_a_jour
from infrastructure.jobs.point_du_matin import executer_point_du_matin
from infrastructure.services import courriel as module_courriel
from infrastructure.services.courriel import SmtpCourrielService, masquer_adresse
from infrastructure.services.jeton_desabonnement import JetonInvalideError, creer_jeton, lire_jeton
from tests.conftest import ajouter_membre, connecter, creer_compte, creer_espace
from tests.test_migrations import config_alembic

API = "/api/v1"
TAW, RAW = 46.5, 23.25            # square sur limon (Zr 0,3 m)
APP_URL = "https://greenguard.example.org"


@pytest.fixture(autouse=True)
def limiteurs():
    limiteur_desabonnement.reinitialiser()
    yield
    limiteur_desabonnement.reinitialiser()


def aujourd_hui() -> date:
    return datetime.now(settings.fuseau).date()


def bilan(db, espace_id: int, epuisement: float, statut: str = "A surveiller", jour: date | None = None) -> None:
    db.add(BilanHydriqueJournalier(
        espace_id=espace_id, date=jour or aujourd_hui(), reserve_utile_fin_journee=TAW - epuisement,
        indice_stress=epuisement / TAW, statut_hydrique=statut, epuisement_debut_mm=max(0.0, epuisement - 3),
        epuisement_fin_mm=epuisement, et0_mm=5, kl=0.8, ks=1, etc_mm=3, pluie_mm=0, pluie_efficace_mm=0,
        arrosage_mm=0, drainage_mm=0, taw_mm=TAW, raw_mm=RAW, version_modele=VERSION_MODELE,
    ))
    db.commit()


def espace_avec_bilan(client, db, headers, epuisement: float, statut: str = "A surveiller", **champs) -> dict:
    espace = creer_espace(client, headers, type_espace="Square", type_sol="Limoneux", **champs)
    bilan(db, espace["id"], epuisement, statut)
    return espace


def id_de(client, headers) -> int:
    return client.get(f"{API}/users/me", headers=headers).json()["id"]


def alerte(db, user_id: int, espace_id: int | None, type_: str = "arrosage_a_prevoir",
           message: str = "Arrosage à prévoir.", cree_le: datetime | None = None) -> int:
    notification = Notification(user_id=user_id, espace_id=espace_id, type=type_, message=message)
    if cree_le is not None:
        notification.cree_le = cree_le
    db.add(notification)
    db.commit()
    return notification.id


def liste(client, headers, **params) -> list[dict]:
    r = client.get(f"{API}/notifications/", headers=headers, params=params)
    assert r.status_code == 200, r.text
    return r.json()


# --- Domaine : action proposée, zone, plan d'arrosage -----------------------------------------------------

@pytest.mark.parametrize("type_, espace, du_jour, peut, interdit, en_attente, attendu", [
    ("arrosage_a_prevoir", 1, True, True, False, False, PLANIFIER_ARROSAGE),
    ("stress_hydrique", 1, True, True, False, False, PLANIFIER_ARROSAGE),
    ("arrosage_a_prevoir", 1, False, True, False, False, VOIR),      # alerte d'un jour passé
    ("arrosage_a_prevoir", 1, True, False, False, False, VOIR),      # lecteur
    ("arrosage_a_prevoir", 1, True, True, True, False, VOIR),        # interdit toute la journée
    ("arrosage_a_prevoir", 1, True, True, False, True, VOIR),        # déjà planifié
    ("info", 1, True, True, False, False, VOIR),                     # alerte sans arrosage
    ("arrosage_a_prevoir", None, True, True, False, False, None),    # sans espace
])
def test_action_possible(type_, espace, du_jour, peut, interdit, en_attente, attendu):
    assert action_possible(type_, espace, du_jour, peut, interdit, en_attente) == attendu


def test_libelle_zone_saisie_puis_zone_intelligente():
    assert libelle_zone("  Nord ", ["Zone 1"]) == "Nord"
    assert libelle_zone("", ["Zone 1", "Zone 2"]) == "Zone 1"
    assert libelle_zone(None, []) is None


def test_debut_et_description_de_l_arrosage_planifie():
    fuseau = settings.fuseau
    j = date(2026, 7, 13)
    avant = datetime.combine(j, time(5), tzinfo=fuseau)
    assert debut_arrosage_planifie(j, fuseau, avant) == datetime(2026, 7, 13, 4, 0, tzinfo=UTC)   # 6 h, heure d'été
    assert debut_arrosage_planifie(j, fuseau, datetime.combine(j, time(9), tzinfo=fuseau)) is None
    assert description_arrosage_planifie(j + timedelta(days=1), j, "Pour remplir la réserve : 30 mm.", "11 h–18 h") == (
        "Planifié depuis l'alerte : arroser au plus tard le mardi 14 juillet. Pour remplir la réserve : 30 mm. "
        "Arroser hors 11 h–18 h (arrêté sécheresse).")
    assert "volume à préciser" in description_arrosage_planifie(j, j, None, None)
    assert "au plus tard aujourd'hui" in description_arrosage_planifie(j, j, None, None)


# --- Domaine : rédaction du point du matin ----------------------------------------------------------------

def point_exemple(**champs) -> PointDuMatin:
    valeurs = dict(
        jour=date(2026, 7, 13), organisation="Ville de Lyon",
        a_arroser=[ArretDuMatin("Square <Voltaire>", True, 2600.4, "11:00–18:00"), ArretDuMatin("Parc", False, None)],
        a_arroser_demain=2, interdits=[EspaceInterdit("Jardin & Cie", "Arrosage interdit toute la journée (crise).")],
        niveau_secheresse_max="crise", espaces_interdits_secheresse=1, espaces_avec_plage=1,
    )
    valeurs.update(champs)
    return PointDuMatin(**valeurs)


def test_point_du_matin_texte_et_html():
    courriel = rediger_point_du_matin(point_exemple(), APP_URL, f"{APP_URL}/desabonnement?jeton=abc")
    assert courriel.sujet == "Point du matin du lundi 13 juillet : 2 espaces à arroser (dont 1 critique)"
    assert "- Square <Voltaire> : critique, 2 600 L, hors 11 h–18 h" in courriel.texte
    assert "- Parc : à arroser aujourd'hui" in courriel.texte
    assert "2 espaces à arroser demain au plus tard." in courriel.texte
    assert "Jardin & Cie : Arrosage interdit toute la journée (crise)." in courriel.texte
    assert "niveau le plus élevé sur vos espaces : crise" in courriel.texte
    assert f"Ouvrir GreenGuard : {APP_URL}" in courriel.texte
    assert f"Se désabonner : {APP_URL}/desabonnement?jeton=abc" in courriel.texte
    # HTML : toute saisie échappée, liens présents
    assert "Square &lt;Voltaire&gt;" in courriel.html and "<Voltaire>" not in courriel.html
    assert "Jardin &amp; Cie" in courriel.html
    assert f'href="{APP_URL}/desabonnement?jeton=abc"' in courriel.html


def test_point_du_matin_rien_a_arroser_et_liste_tronquee():
    vide = rediger_point_du_matin(point_exemple(a_arroser=[], a_arroser_demain=0, interdits=[],
                                                niveau_secheresse_max="aucune", espaces_interdits_secheresse=0,
                                                espaces_avec_plage=0), APP_URL, APP_URL)
    assert vide.sujet == "Point du matin du lundi 13 juillet : rien à arroser aujourd'hui"
    assert "Aucun espace à arroser aujourd'hui." in vide.texte
    assert "aucune restriction en vigueur" in vide.texte

    nombreux = [ArretDuMatin(f"Espace {i}", False, 100) for i in range(ARRETS_AFFICHES_MAX + 3)]
    long = rediger_point_du_matin(point_exemple(a_arroser=nombreux), APP_URL, APP_URL)
    assert f"Espace {ARRETS_AFFICHES_MAX - 1} :" in long.texte and f"Espace {ARRETS_AFFICHES_MAX} :" not in long.texte
    assert "… et 3 autres" in long.texte


def test_plage_lisible():
    assert plage_lisible("11:00–18:00") == "11 h–18 h"
    assert plage_lisible("08:30-20:00") == "8 h 30–20 h"
    assert plage_lisible("n'importe quoi") == "n'importe quoi"


# --- API : liste enrichie et regroupement par zone ---------------------------------------------------------

def test_liste_enrichie_espace_zone_et_action_selon_le_role(client, db, meteo):
    alice = creer_compte(client)
    technicien = ajouter_membre(client, db, alice, "tech@example.com", "technicien")
    lecteur = ajouter_membre(client, db, alice, "elu@example.com", "lecteur")
    nord = espace_avec_bilan(client, db, alice, 30.0, nom="Square Nord", zone="Nord")
    sans_zone = espace_avec_bilan(client, db, alice, 30.0, nom="Square Gare")
    organisation_id = client.get(f"{API}/users/me", headers=alice).json()["organisation"]["id"]
    for automatique in db.query(ZoneIntelligente).all():      # zones créées avec les espaces : on les remplace
        db.delete(automatique)
    db.add(ZoneIntelligente(nom="Zone Gare", organisation_id=organisation_id))
    db.commit()
    zone = db.query(ZoneIntelligente).one()
    zone.espaces.append(db.get(EspaceVert, sans_zone["id"]))
    db.commit()

    tech_id, lecteur_id = id_de(client, technicien), id_de(client, lecteur)
    alerte(db, tech_id, nord["id"])
    alerte(db, tech_id, sans_zone["id"], "stress_hydrique")
    hier = datetime.now(UTC) - timedelta(days=1, hours=1)
    alerte(db, tech_id, nord["id"], cree_le=hier)
    alerte(db, tech_id, None, "info", "Bienvenue")
    alerte(db, lecteur_id, nord["id"])

    notes = liste(client, technicien)
    assert len(notes) == 4
    assert {n["zone"] for n in notes} == {"Nord", "Zone Gare", None}
    du_jour = [n for n in notes if n["espace_nom"] == "Square Nord" and n["action_possible"] == PLANIFIER_ARROSAGE]
    assert len(du_jour) == 1 and du_jour[0]["is_read"] is False and du_jour[0]["reporte_jusqu_au"] is None
    assert [n["action_possible"] for n in notes if n["espace_nom"] == "Square Gare"] == [PLANIFIER_ARROSAGE]
    assert sum(1 for n in notes if n["espace_nom"] == "Square Nord" and n["action_possible"] == VOIR) == 1  # hier
    sans_espace = next(n for n in notes if n["espace_id"] is None)
    assert sans_espace["action_possible"] is None and sans_espace["zone"] is None

    # Le lecteur voit ses alertes mais ne peut que les consulter
    assert [n["action_possible"] for n in liste(client, lecteur)] == [VOIR]
    # La route de la barre de navigation renvoie les mêmes champs
    assert client.get(f"{API}/users/me/notifications", headers=technicien).json()[0].keys() == notes[0].keys()


def test_liste_isolee_par_utilisateur_et_organisation(client, db, meteo):
    alice = creer_compte(client)
    bob = creer_compte(client, "bob@example.com")
    espace = espace_avec_bilan(client, db, alice, 30.0)
    alerte(db, id_de(client, alice), espace["id"])
    assert liste(client, bob) == []
    client.cookies.clear()
    assert client.get(f"{API}/notifications/").status_code == 401


# --- API : planifier un arrosage depuis l'alerte ---------------------------------------------------------

def test_planifier_cree_l_arrosage_avec_la_dose_recommandee(client, db, meteo):
    alice = creer_compte(client)
    technicien = ajouter_membre(client, db, alice, "tech@example.com", "technicien")
    espace = espace_avec_bilan(client, db, alice, 30.0, nom="Square Gare", type_irrigation="Aspersion")
    autre_technicien = ajouter_membre(client, db, alice, "tech2@example.com", "technicien")
    note = alerte(db, id_de(client, technicien), espace["id"])
    note_collegue = alerte(db, id_de(client, autre_technicien), espace["id"])
    decision = client.get(f"{API}/espaces-verts/{espace['id']}/prevision", headers=alice).json()["decision"]
    assert decision["code"] == "arroser"

    r = client.post(f"{API}/notifications/{note}/planifier", headers=technicien)
    assert r.status_code == 201, r.text
    corps = r.json()
    intervention = corps["intervention"]
    assert intervention["type"] == "arrosage" and intervention["statut"] == "planifiee"
    assert intervention["espace_id"] == espace["id"]
    assert intervention["volume_eau_l"] == decision["dose_recommandee"]["litres"]
    limite = date.fromisoformat(decision["date_limite"])
    attendu = datetime.combine(limite, time(6), tzinfo=settings.fuseau).astimezone(UTC)
    assert datetime.fromisoformat(intervention["planifiee_le"].replace("Z", "+00:00")).replace(tzinfo=UTC) == attendu
    assert intervention["description"].startswith("Planifié depuis l'alerte : arroser au plus tard le ")
    assert "Pour remplir la réserve" in intervention["description"]
    assert corps["notification"]["is_read"] is True
    assert corps["notification"]["action_possible"] == VOIR and corps["notification"]["arrosage_en_attente"] is True
    assert intervention["arrosage_compte_mm"] is None          # planifié : rien n'est compté dans le bilan

    # Déjà planifié : plus de bouton, ni pour lui ni pour son collègue ; un second appel est refusé
    assert next(n for n in liste(client, autre_technicien) if n["id"] == note_collegue)["action_possible"] == VOIR
    r = client.post(f"{API}/notifications/{note_collegue}/planifier", headers=autre_technicien)
    assert r.status_code == 409 and "déjà planifié" in r.json()["detail"]
    assert db.query(Intervention).count() == 1


def test_planifier_espace_critique_dose_du_jour(client, db, meteo):
    alice = creer_compte(client)
    espace = espace_avec_bilan(client, db, alice, 40.0, "Critique", nom="Square Sec")
    note = alerte(db, id_de(client, alice), espace["id"], "stress_hydrique")
    r = client.post(f"{API}/notifications/{note}/planifier", headers=alice)
    assert r.status_code == 201, r.text
    assert "au plus tard aujourd'hui" in r.json()["intervention"]["description"]
    assert r.json()["intervention"]["volume_eau_l"] > 0


def test_planifier_refuse_sans_besoin_ou_alerte_ancienne(client, db, meteo):
    alice = creer_compte(client)
    plein = espace_avec_bilan(client, db, alice, 2.0, "Optimal", nom="Square Plein")
    note = alerte(db, id_de(client, alice), plein["id"])
    r = client.post(f"{API}/notifications/{note}/planifier", headers=alice)
    assert r.status_code == 409 and r.json()["detail"].startswith("Plus d'arrosage à prévoir sur « Square Plein »")

    espace = espace_avec_bilan(client, db, alice, 30.0)
    ancienne = alerte(db, id_de(client, alice), espace["id"], cree_le=datetime.now(UTC) - timedelta(days=2))
    r = client.post(f"{API}/notifications/{ancienne}/planifier", headers=alice)
    assert r.status_code == 409 and "jour passé" in r.json()["detail"]
    sans_espace = alerte(db, id_de(client, alice), None, "info")
    assert client.post(f"{API}/notifications/{sans_espace}/planifier", headers=alice).status_code == 404
    assert db.query(Intervention).count() == 0


def test_planifier_droits_et_isolation(client, db, meteo):
    alice = creer_compte(client)
    lecteur = ajouter_membre(client, db, alice, "elu@example.com", "lecteur")
    bob = creer_compte(client, "bob@example.com")
    espace = espace_avec_bilan(client, db, alice, 30.0)
    note_alice = alerte(db, id_de(client, alice), espace["id"])
    note_lecteur = alerte(db, id_de(client, lecteur), espace["id"])
    assert client.post(f"{API}/notifications/{note_lecteur}/planifier", headers=lecteur).status_code == 403
    # Bob (autre organisation) ne peut agir ni sur la notification d'Alice, ni sur une alerte visant son espace
    assert client.post(f"{API}/notifications/{note_alice}/planifier", headers=bob).status_code == 404
    note_bob = alerte(db, id_de(client, bob), espace["id"])
    assert client.post(f"{API}/notifications/{note_bob}/planifier", headers=bob).status_code == 404
    assert client.post(f"{API}/notifications/999999/planifier", headers=alice).status_code == 404
    assert db.query(Intervention).count() == 0


def test_planifier_sous_interdiction_secheresse(client, db, meteo, vigieau):
    alice = creer_compte(client)
    espace = espace_avec_bilan(client, db, alice, 30.0)
    note = alerte(db, id_de(client, alice), espace["id"])
    vigieau.niveau = "crise"
    assert client.post(f"{API}/secheresse/actualiser", headers=alice).status_code == 200
    assert liste(client, alice)[0]["action_possible"] == VOIR      # interdit toute la journée : pas de bouton
    r = client.post(f"{API}/notifications/{note}/planifier", headers=alice)
    assert r.status_code == 409
    assert db.query(Intervention).count() == 0


# --- API : reporter 24 h, tout marquer comme lu --------------------------------------------------------

def test_reporter_masque_24_h_les_alertes_du_meme_espace(client, db, meteo):
    alice = creer_compte(client)
    technicien = ajouter_membre(client, db, alice, "tech@example.com", "technicien")
    espace = espace_avec_bilan(client, db, alice, 30.0)
    autre = espace_avec_bilan(client, db, alice, 30.0, nom="Square Autre")
    tech_id = id_de(client, technicien)
    note = alerte(db, tech_id, espace["id"])
    ancienne = alerte(db, tech_id, espace["id"], "stress_hydrique", cree_le=datetime.now(UTC) - timedelta(days=1))
    note_autre = alerte(db, tech_id, autre["id"])
    note_admin = alerte(db, id_de(client, alice), espace["id"])

    avant = datetime.now(UTC)
    r = client.post(f"{API}/notifications/{note}/reporter", headers=technicien)
    assert r.status_code == 200, r.text
    assert r.json()["reportees"] == 2
    fin = datetime.fromisoformat(r.json()["notification"]["reporte_jusqu_au"].replace("Z", "+00:00"))
    ecart = fin.replace(tzinfo=fin.tzinfo or UTC) - avant
    assert timedelta(hours=23, minutes=59) < ecart <= timedelta(hours=24, seconds=5)

    assert [n["id"] for n in liste(client, technicien)] == [note_autre]
    assert {n["id"] for n in liste(client, technicien, reportees="true")} == {note, ancienne, note_autre}
    assert [n["id"] for n in liste(client, alice)] == [note_admin]         # report personnel
    # Report échu : l'alerte réapparaît
    db.get(Notification, note).reporte_jusqu_au = datetime.now(UTC) - timedelta(minutes=1)
    db.commit()
    assert note in {n["id"] for n in liste(client, technicien)}

    lecteur = ajouter_membre(client, db, alice, "elu@example.com", "lecteur")
    note_lecteur = alerte(db, id_de(client, lecteur), espace["id"])
    assert client.post(f"{API}/notifications/{note_lecteur}/reporter", headers=lecteur).status_code == 200
    assert client.post(f"{API}/notifications/{note_admin}/reporter", headers=technicien).status_code == 404


def test_le_worker_emet_les_nouvelles_alertes_deja_reportees(client, db, meteo):
    alice = creer_compte(client)
    espace = creer_espace(client, alice, type_espace="Square", type_sol="Limoneux", nom="Square Gare")
    bilan(db, espace["id"], 28.0, jour=aujourd_hui() - timedelta(days=1))
    alice_id = id_de(client, alice)
    ancienne = alerte(db, alice_id, espace["id"], cree_le=datetime.now(UTC) - timedelta(days=1))
    assert client.post(f"{API}/notifications/{ancienne}/reporter", headers=alice).status_code == 200
    fin = db.get(Notification, ancienne).reporte_jusqu_au

    executer_mise_a_jour(db, meteo_service=meteo)
    db.expire_all()
    nouvelle = db.query(Notification).filter(Notification.id != ancienne).one()
    assert nouvelle.espace_id == espace["id"] and nouvelle.reporte_jusqu_au == fin
    assert liste(client, alice) == []


def test_tout_marquer_comme_lu(client, db, meteo):
    alice = creer_compte(client)
    bob = creer_compte(client, "bob@example.com")
    alice_id, bob_id = id_de(client, alice), id_de(client, bob)
    for _ in range(3):
        alerte(db, alice_id, None, "info")
    alerte(db, bob_id, None, "info")
    r = client.post(f"{API}/notifications/tout-marquer-lu", headers=alice)
    assert r.status_code == 200 and r.json() == {"marquees": 3}
    assert all(n["is_read"] for n in liste(client, alice))
    assert [n["is_read"] for n in liste(client, bob)] == [False]
    assert client.post(f"{API}/notifications/tout-marquer-lu", headers=alice).json() == {"marquees": 0}
    note = liste(client, bob)[0]["id"]
    assert client.post(f"{API}/notifications/{note}/mark-as-read", headers=alice).status_code == 404
    assert client.post(f"{API}/notifications/{note}/mark-as-read", headers=bob).json()["is_read"] is True


# --- Préférence et désabonnement --------------------------------------------------------------------------

def test_preference_point_du_matin(client, db, meteo):
    alice = creer_compte(client)
    lecteur = ajouter_membre(client, db, alice, "elu@example.com", "lecteur")
    assert client.get(f"{API}/users/me", headers=alice).json()["point_du_matin"] is False
    r = client.put(f"{API}/users/me/preferences", json={"point_du_matin": True}, headers=lecteur)
    assert r.status_code == 200 and r.json()["point_du_matin"] is True
    assert client.put(f"{API}/users/me/preferences", json={"point_du_matin": None}, headers=lecteur).json()[
        "point_du_matin"] is True
    assert client.put(f"{API}/users/me/preferences", json={"point_du_matin": "peut-être"},
                      headers=lecteur).status_code == 422
    assert client.get(f"{API}/users/me", headers=alice).json()["point_du_matin"] is False   # préférence personnelle
    client.cookies.clear()
    assert client.put(f"{API}/users/me/preferences", json={"point_du_matin": True}).status_code == 401


def test_desabonnement_par_lien_signe(client, db, meteo):
    alice = creer_compte(client)
    client.put(f"{API}/users/me/preferences", json={"point_du_matin": True}, headers=alice)
    alice_id = id_de(client, alice)
    client.cookies.clear()
    jeton = creer_jeton(alice_id)
    assert lire_jeton(jeton) == (alice_id, "point_du_matin")
    r = client.post(f"{API}/notifications/desabonnement", json={"jeton": jeton})
    assert r.status_code == 200 and r.json() == {"point_du_matin": False}
    db.expire_all()
    assert db.get(User, alice_id).point_du_matin is False
    assert client.post(f"{API}/notifications/desabonnement", json={"jeton": jeton}).status_code == 200  # rejouable

    # Jetons refusés : falsifié, expiré, jeton de session, compte inconnu
    session = client.post(f"{API}/auth/login", data={"username": "alice@example.com",
                                                      "password": "motdepasse-solide-42"}).json()["access_token"]
    expire = creer_jeton(alice_id, maintenant=datetime.now(UTC) - timedelta(days=400))
    for mauvais in (jeton[:-2] + "xx", expire, session, creer_jeton(999999)):
        r = client.post(f"{API}/notifications/desabonnement", json={"jeton": mauvais})
        assert r.status_code == 400 and r.json()["detail"] == "Lien de désabonnement invalide ou expiré."
    # Le jeton de désabonnement n'ouvre aucune session
    assert client.get(f"{API}/users/me", headers={"Authorization": f"Bearer {jeton}"}).status_code == 401
    with pytest.raises(JetonInvalideError):
        lire_jeton("pas-un-jeton")


def test_desabonnement_limite(client, meteo):
    for _ in range(20):
        client.post(f"{API}/notifications/desabonnement", json={"jeton": "x"})
    assert client.post(f"{API}/notifications/desabonnement", json={"jeton": "x"}).status_code == 429


# --- Point du matin : tâche d'envoi (SMTP simulé) ----------------------------------------------------------

class FauxCourriel(ICourrielService):
    def __init__(self, configure_: bool = True):
        self._configure = configure_
        self.envois: list[dict] = []

    @property
    def configure(self) -> bool:
        return self._configure

    def envoyer(self, destinataire, sujet, texte, html=None, en_tetes=None) -> bool:
        self.envois.append({"a": destinataire, "sujet": sujet, "texte": texte, "html": html,
                            "en_tetes": dict(en_tetes or {})})
        return self._configure


@pytest.fixture
def avec_app_url(monkeypatch):
    monkeypatch.setattr("infrastructure.jobs.point_du_matin.settings", replace(settings, app_url=APP_URL))


def abonner(client, headers) -> None:
    assert client.put(f"{API}/users/me/preferences", json={"point_du_matin": True}, headers=headers).status_code == 200


def test_point_du_matin_envoye_aux_seuls_abonnes(client, db, meteo, avec_app_url):
    alice = creer_compte(client, organisation="Ville de Lyon")
    technicien = ajouter_membre(client, db, alice, "tech@example.com", "technicien")
    ajouter_membre(client, db, alice, "elu@example.com", "lecteur")                # non abonné
    inactif = ajouter_membre(client, db, alice, "parti@example.com", "technicien")
    bob = creer_compte(client, "bob@example.com", organisation="Ville de Bron")
    for headers in (alice, technicien, inactif, bob):
        abonner(client, headers)
    db.query(User).filter_by(email="parti@example.com").one().is_active = False
    db.commit()
    espace_avec_bilan(client, db, alice, 40.0, "Critique", nom="Square Sec", surface_m2=100)
    espace_avec_bilan(client, db, alice, 30.0, nom="Square Gare")
    espace_avec_bilan(client, db, bob, 2.0, "Optimal", nom="Square Bob")

    faux = FauxCourriel()
    rapport = executer_point_du_matin(db, meteo_service=meteo, courriel_service=faux)
    assert (rapport.organisations, rapport.abonnes, rapport.envoyes) == (2, 3, 3)
    par_destinataire = {e["a"]: e for e in faux.envois}
    assert set(par_destinataire) == {"alice@example.com", "tech@example.com", "bob@example.com"}

    lyon = par_destinataire["alice@example.com"]
    assert lyon["sujet"].endswith(": 1 espace à arroser (dont 1 critique)")
    assert "Voici le point du matin de Ville de Lyon" in lyon["texte"]
    assert "- Square Sec : critique" in lyon["texte"]
    assert "1 espace à arroser demain au plus tard." in lyon["texte"]      # Square Gare : critique à J+2
    assert "Square Bob" not in lyon["texte"]                                 # isolation entre organisations
    assert "Sécheresse" in lyon["texte"] and lyon["html"].startswith("<!doctype html>")
    # Aucune donnée personnelle : ni nom ni adresse du destinataire
    assert "alice@example.com" not in lyon["texte"] and "Alice" not in lyon["texte"]
    lien = lyon["en_tetes"]["List-Unsubscribe"].strip("<>")
    assert lien.startswith(f"{APP_URL}/desabonnement?jeton=") and f"Se désabonner : {lien}" in lyon["texte"]
    assert par_destinataire["tech@example.com"]["en_tetes"]["List-Unsubscribe"] != lyon["en_tetes"]["List-Unsubscribe"]
    assert "rien à arroser aujourd'hui" in par_destinataire["bob@example.com"]["sujet"]

    # Un seul envoi par jour, même si la tâche est relancée
    assert executer_point_du_matin(db, meteo_service=meteo, courriel_service=faux).envoyes == 0
    assert len(faux.envois) == 3

    # Le lien de l'e-mail désabonne : le lendemain, Alice ne reçoit plus rien
    client.cookies.clear()
    jeton = lien.split("jeton=")[1]
    assert client.post(f"{API}/notifications/desabonnement", json={"jeton": jeton}).status_code == 200
    demain = datetime.now(UTC) + timedelta(days=1)
    executer_point_du_matin(db, meteo_service=meteo, courriel_service=faux, maintenant=demain)
    assert {e["a"] for e in faux.envois[3:]} == {"tech@example.com", "bob@example.com"}


def test_point_du_matin_sans_smtp_ni_app_url(client, db, meteo, monkeypatch, caplog):
    alice = creer_compte(client)
    abonner(client, alice)
    faux = FauxCourriel(configure_=False)
    monkeypatch.setattr("infrastructure.jobs.point_du_matin.settings", replace(settings, app_url=APP_URL))
    rapport = executer_point_du_matin(db, meteo_service=meteo, courriel_service=faux)
    assert rapport.abonnes == 1 and rapport.envoyes == 0
    db.expire_all()
    assert db.query(User).one().point_du_matin_envoye_le is None        # rien n'est parti : rien de marqué

    monkeypatch.setattr("infrastructure.jobs.point_du_matin.settings", replace(settings, app_url=None))
    faux.envois.clear()
    with caplog.at_level("WARNING"):
        assert executer_point_du_matin(db, meteo_service=meteo, courriel_service=faux).abonnes == 0
    assert faux.envois == [] and "APP_URL" in caplog.text


def test_point_du_matin_une_organisation_en_echec_n_empeche_pas_les_autres(client, db, meteo, avec_app_url,
                                                                            monkeypatch):
    alice = creer_compte(client, organisation="Ville en panne")
    bob = creer_compte(client, "bob@example.com", organisation="Ville de Bron")
    abonner(client, alice)
    abonner(client, bob)
    from infrastructure.jobs import point_du_matin as job
    origine = job.point_de_l_organisation

    def en_panne(nom, tournee, etat):
        if nom == "Ville en panne":
            raise RuntimeError("panne")
        return origine(nom, tournee, etat)
    monkeypatch.setattr(job, "point_de_l_organisation", en_panne)
    faux = FauxCourriel()
    assert executer_point_du_matin(db, meteo_service=meteo, courriel_service=faux).envoyes == 1
    assert [e["a"] for e in faux.envois] == ["bob@example.com"]


def test_rattrapage_du_point_du_matin_au_demarrage():
    fuseau = settings.fuseau
    jour = date(2026, 10, 7)
    a = lambda h: datetime.combine(jour, time(h), tzinfo=fuseau)  # noqa: E731
    assert not planification.point_du_matin_a_rattraper(a(6))
    assert planification.point_du_matin_a_rattraper(a(settings.point_du_matin_heure))
    assert planification.point_du_matin_a_rattraper(a(11))
    assert not planification.point_du_matin_a_rattraper(a(12))


# --- Service SMTP ------------------------------------------------------------------------------------------

class FauxSMTP:
    instances: list["FauxSMTP"] = []
    echec: Exception | None = None

    def __init__(self, host, port, timeout=None, context=None):
        self.host, self.port, self.timeout, self.context = host, port, timeout, context
        self.tls = False
        self.identifiants = None
        self.messages = []
        FauxSMTP.instances.append(self)
        if FauxSMTP.echec is not None:
            raise FauxSMTP.echec

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, context=None):
        self.tls = True

    def login(self, utilisateur, mot_de_passe):
        self.identifiants = (utilisateur, mot_de_passe)

    def send_message(self, message):
        self.messages.append(message)


@pytest.fixture
def faux_smtp(monkeypatch):
    FauxSMTP.instances, FauxSMTP.echec = [], None
    monkeypatch.setattr(module_courriel.smtplib, "SMTP", FauxSMTP)
    monkeypatch.setattr(module_courriel.smtplib, "SMTP_SSL", type("FauxSMTPSSL", (FauxSMTP,), {"ssl": True}))
    return FauxSMTP


def test_smtp_starttls_authentifie_texte_et_html(faux_smtp):
    service = SmtpCourrielService(host="smtp.example.org", port=587, securite="starttls", utilisateur="gg",
                                  mot_de_passe="secret", expediteur="GreenGuard <noreply@example.org>", timeout_s=5)
    assert service.envoyer("agent@example.org", "Sujet\r\nBcc: pirate@example.org", "Texte", "<p>HTML</p>",
                           {"List-Unsubscribe": "<https://x/desabonnement>"}) is True
    connexion = faux_smtp.instances[0]
    assert (connexion.host, connexion.port, connexion.timeout, connexion.tls) == ("smtp.example.org", 587, 5, True)
    assert connexion.identifiants == ("gg", "secret")
    message = connexion.messages[0]
    assert message["To"] == "agent@example.org" and message["From"] == "GreenGuard <noreply@example.org>"
    assert message["Subject"] == "Sujet Bcc: pirate@example.org" and message["Bcc"] is None   # pas d'injection
    assert message["List-Unsubscribe"] == "<https://x/desabonnement>"
    assert message["Auto-Submitted"] == "auto-generated"
    assert [p.get_content_type() for p in message.iter_parts()] == ["text/plain", "text/html"]


def test_smtp_ssl_et_relais_sans_chiffrement(faux_smtp):
    assert SmtpCourrielService(host="smtp.example.org", port=465, securite="ssl").envoyer("a@b.fr", "S", "T")
    assert getattr(faux_smtp.instances[-1], "ssl", False) is True
    assert SmtpCourrielService(host="mailpit", port=1025, securite="aucune", utilisateur="").envoyer("a@b.fr", "S", "T")
    relais = faux_smtp.instances[-1]
    assert relais.tls is False and relais.identifiants is None


def test_smtp_en_echec_ou_non_configure_ne_leve_jamais(faux_smtp, caplog):
    faux_smtp.echec = smtplib.SMTPConnectError(421, "indisponible")
    with caplog.at_level("WARNING"):
        assert SmtpCourrielService(host="smtp.example.org").envoyer("agent@example.org", "S", "T") is False
    assert "a***@example.org" in caplog.text and "agent@example.org" not in caplog.text
    faux_smtp.echec = OSError("réseau")
    assert SmtpCourrielService(host="smtp.example.org").envoyer("agent@example.org", "S", "T") is False

    faux_smtp.instances.clear()
    faux_smtp.echec = None
    sans_serveur = SmtpCourrielService(host="")
    assert sans_serveur.configure is False
    with caplog.at_level("INFO"):
        assert sans_serveur.envoyer("agent@example.org", "Point du matin", "Corps") is False
    assert "SMTP non configuré" in caplog.text and faux_smtp.instances == []
    assert SmtpCourrielService(host="smtp.example.org").envoyer("pas-une-adresse", "S", "T") is False
    assert masquer_adresse("x") == "***"


def test_configuration_smtp_validee(monkeypatch):
    from config import Settings
    monkeypatch.setenv("SMTP_SECURITE", "tls13")
    with pytest.raises(RuntimeError, match="SMTP_SECURITE"):
        Settings()
    monkeypatch.setenv("SMTP_SECURITE", "ssl")
    monkeypatch.setenv("APP_URL", "javascript:alert(1)")
    with pytest.raises(RuntimeError, match="APP_URL"):
        Settings()
    monkeypatch.setenv("APP_URL", "https://greenguard.example.org")
    monkeypatch.setenv("POINT_DU_MATIN_HEURE", "24")
    with pytest.raises(RuntimeError, match="POINT_DU_MATIN_HEURE"):
        Settings()
    monkeypatch.setenv("POINT_DU_MATIN_HEURE", "7")
    assert Settings().app_url == "https://greenguard.example.org"


# --- Migration f01 -----------------------------------------------------------------------------------------

def test_migration_f01_personne_abonne_et_retour_arriere(monkeypatch):
    url = f"sqlite:///{os.path.join(tempfile.mkdtemp(), 'f01.db')}"
    config = config_alembic(monkeypatch, url)
    command.upgrade(config, "0007_plantations")
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO organisations (id, nom, slug) VALUES (1, 'Ville', 'ville')"))
        conn.execute(text("INSERT INTO users (id, name, email, hashed_password, organisation_id, role) "
                          "VALUES (1, 'Agent', 'agent@example.com', 'h', 1, 'technicien')"))
        conn.execute(text("INSERT INTO notifications (user_id, message) VALUES (1, 'Bonjour')"))
    command.upgrade(config, "head")
    with engine.connect() as conn:
        assert conn.execute(text("SELECT point_du_matin, point_du_matin_envoye_le FROM users")).one() == (0, None)
        assert conn.execute(text("SELECT reporte_jusqu_au FROM notifications")).scalar() is None
    command.downgrade(config, "0007_plantations")
    colonnes = {c["name"] for c in inspect(engine).get_columns("users")}
    assert "point_du_matin" not in colonnes
    with engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM notifications")).scalar() == 1
    engine.dispose()


def test_connexion_inchangee_apres_abonnement(client, db, meteo):
    """Le profil et la session restent ceux d'avant (aucun champ requis ajouté au compte)."""
    alice = creer_compte(client)
    abonner(client, alice)
    assert connecter(client, "alice@example.com")
