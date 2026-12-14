"""Plantations sous garantie (CRUD, droits, taux de reprise, dérogation sécheresse) et tournée d'arrosage du jour
(plus proche voisin, rotations de citerne, restrictions, arrêt « fait », isolation, droits)."""
import os
import tempfile
from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from domain.logic.droits import ADMIN, GESTIONNAIRE, LECTEUR, TECHNICIEN, champs_plantation_interdits
from domain.logic.plantations import (
    ECHEC,
    EN_GARANTIE,
    REMPLACEE,
    REPRISE,
    LignePlantation,
    date_plantation_effective,
    fin_garantie_par_defaut,
    garantie_a_constater,
    taux_de_reprise,
)
from domain.logic.tournees import (
    A_FAIRE_AUJOURD_HUI,
    A_FAIRE_PLUS_TARD,
    CRITIQUE_AUJOURD_HUI,
    ArretCandidat,
    Point,
    decouper_en_rotations,
    erreurs_parametres_tournee,
    haversine_km,
    parametres_tournee,
    planifier_tournee,
    plus_proche_voisin,
    prioriser,
)
from domain.models import BilanHydriqueJournalier, Intervention
from tests.conftest import ajouter_membre, creer_compte, creer_espace
from tests.test_migrations import config_alembic
from tests.test_secheresse import aujourd_hui, espace_avec_bilan, hier_a, poser_niveau

API = "/api/v1"
J = date(2026, 7, 15)


def arret(espace_id: int, lon: float, litres: float | None = 1000, priorite: int = 4, criticite: int = 1,
          lat: float = 45.0, reserve: float | None = 50) -> ArretCandidat:
    return ArretCandidat(espace_id=espace_id, latitude=lat, longitude=lon, litres=litres, priorite=priorite,
                         criticite=criticite, reserve_percent=reserve)


# --- Tournée : domaine pur -----------------------------------------------------------------------

def test_haversine():
    paris, lyon = Point(48.8566, 2.3522), Point(45.7640, 4.8357)
    assert haversine_km(paris, lyon) == pytest.approx(392, abs=2)
    assert haversine_km(lyon, lyon) == 0
    assert haversine_km(Point(0, 0), Point(0, 1)) == pytest.approx(111.2, abs=0.1)


def test_plus_proche_voisin_enchaine_depuis_la_derniere_position():
    # Trié par distance au dépôt : 1, 2, 3 ; le plus proche voisin enchaîne 1, 3 (voisin de 1), puis 2
    depot = Point(45.0, 4.0)
    arrets = [arret(1, 4.10), arret(2, 3.85), arret(3, 4.20)]
    ordre = plus_proche_voisin(depot, arrets)
    assert [a.espace_id for a, _ in ordre] == [1, 3, 2]
    assert ordre[0][1] == pytest.approx(haversine_km(depot, Point(45.0, 4.10)))
    assert ordre[1][1] == pytest.approx(haversine_km(Point(45.0, 4.10), Point(45.0, 4.20)))
    assert plus_proche_voisin(depot, []) == []


def test_plus_proche_voisin_a_egalite_le_plus_prioritaire():
    ordre = plus_proche_voisin(Point(45.0, 4.0), [arret(1, 4.1, priorite=4), arret(2, 4.1, priorite=1)])
    assert [a.espace_id for a, _ in ordre] == [2, 1]


def test_priorite_jeunes_plantations_puis_criticite_puis_reserve():
    arrets = [
        arret(1, 4.0, priorite=4, criticite=CRITIQUE_AUJOURD_HUI),
        arret(2, 4.0, priorite=1, criticite=A_FAIRE_PLUS_TARD),
        arret(3, 4.0, priorite=2, criticite=A_FAIRE_AUJOURD_HUI, reserve=40),
        arret(4, 4.0, priorite=2, criticite=CRITIQUE_AUJOURD_HUI),
        arret(5, 4.0, priorite=2, criticite=A_FAIRE_AUJOURD_HUI, reserve=20),
        arret(6, 4.0, priorite=2, criticite=A_FAIRE_AUJOURD_HUI, reserve=None),
    ]
    assert [a.espace_id for a in prioriser(arrets)] == [2, 4, 5, 3, 6, 1]


def test_decoupage_citerne():
    arrets = [arret(1, 4.0, 600), arret(2, 4.0, 300), arret(3, 4.0, 300), arret(4, 4.0, 200)]
    assert [[a.espace_id for a in r] for r in decouper_en_rotations(arrets, 1000)] == [[1, 2], [3, 4]]
    # Remplissage exact : 600 + 400 tient dans 1000
    assert len(decouper_en_rotations([arret(1, 4.0, 600), arret(2, 4.0, 400)], 1000)) == 1
    # Sans capacité : une seule rotation ; liste vide : aucune
    assert len(decouper_en_rotations(arrets, None)) == 1
    assert decouper_en_rotations([], 1000) == []
    # Arrêt plus gros que la citerne : seul dans sa rotation ; sans volume connu : ne consomme rien
    gros = [arret(1, 4.0, 300), arret(2, 4.0, 2500), arret(3, 4.0, None), arret(4, 4.0, 900)]
    assert [[a.espace_id for a in r] for r in decouper_en_rotations(gros, 1000)] == [[1], [2], [3, 4]]


def test_planifier_tournee_priorite_dans_les_rotations_et_plus_proche_voisin_dedans():
    depot = Point(45.0, 4.0)
    # 1 et 2 prioritaires (jeunes plantations) mais loin ; 3 proche du dépôt mais gazon
    arrets = [arret(3, 4.05, 4000, priorite=4), arret(1, 4.30, 4000, priorite=1), arret(2, 4.10, 4000, priorite=1)]
    plan = planifier_tournee(arrets, depot, 9000)
    assert [[p.arret.espace_id for p in r.arrets] for r in plan.rotations] == [[2, 1], [3]]
    assert [p.ordre for r in plan.rotations for p in r.arrets] == [1, 2, 3]
    assert plan.rotations[0].volume_l == 8000 and plan.volume_total_l == 12000
    premiere = plan.rotations[0]
    assert premiere.distance_km == pytest.approx(haversine_km(depot, Point(45, 4.10))
                                                 + haversine_km(Point(45, 4.10), Point(45, 4.30)))
    assert premiere.retour_depot_km == pytest.approx(haversine_km(Point(45, 4.30), depot))
    assert plan.distance_totale_km == pytest.approx(sum(r.distance_km + r.retour_depot_km for r in plan.rotations))
    # Sans citerne : une rotation, ordre du plus proche voisin
    plan = planifier_tournee(arrets, depot)
    assert [p.arret.espace_id for p in plan.rotations[0].arrets] == [3, 2, 1]


def test_planifier_sans_depot_part_du_premier_arret_prioritaire():
    arrets = [arret(1, 4.05, priorite=4), arret(2, 4.30, priorite=1), arret(3, 4.20, priorite=4)]
    plan = planifier_tournee(arrets)
    rotation = plan.rotations[0]
    assert rotation.depart == Point(45.0, 4.30) and rotation.retour_depot_km is None
    assert [p.arret.espace_id for p in rotation.arrets] == [2, 3, 1]
    assert rotation.arrets[0].distance_depuis_precedent_km == 0
    assert planifier_tournee([]).rotations == []


def test_arret_plus_gros_que_la_citerne_et_sans_volume():
    plan = planifier_tournee([arret(1, 4.1, 7000), arret(2, 4.2, None)], Point(45, 4), 3000)
    gros = plan.rotations[0].arrets[0]
    assert gros.depasse_citerne is True and gros.pleins_necessaires == 3
    assert plan.arrets_sans_volume == 1 and plan.volume_total_l == 7000


def test_parametres_tournee_de_l_organisation():
    lus = parametres_tournee({"depot_lat": 45.1, "depot_lon": 4.2, "capacite_citerne_l": 8000})
    assert lus.depot == Point(45.1, 4.2) and lus.capacite_citerne_l == 8000
    for illisibles in ({"depot_lat": "45", "depot_lon": 4}, {"depot_lat": 45}, {"depot_lat": 95, "depot_lon": 4},
                       {"depot_lat": True, "depot_lon": 4}, {"capacite_citerne_l": -5}, {"capacite_citerne_l": "x"},
                       None, []):
        assert parametres_tournee(illisibles).depot is None
        assert parametres_tournee(illisibles).capacite_citerne_l is None
    assert erreurs_parametres_tournee({"depot_lat": 45.0, "depot_lon": 4.0, "capacite_citerne_l": 5000}) == []
    assert erreurs_parametres_tournee({"autre": 1}) == []
    assert len(erreurs_parametres_tournee({"depot_lat": 45.0})) == 1
    assert len(erreurs_parametres_tournee({"depot_lat": 100, "depot_lon": "4", "capacite_citerne_l": 0})) == 3


# --- Plantations : domaine pur -------------------------------------------------------------------

def test_taux_de_reprise_pondere_par_annee():
    lignes = [
        LignePlantation(2024, REPRISE, 8), LignePlantation(2024, ECHEC, 1), LignePlantation(2024, REMPLACEE, 1),
        LignePlantation(2025, EN_GARANTIE, 30), LignePlantation(2023, REPRISE, 5),
    ]
    par_annee, ensemble = taux_de_reprise(lignes)
    assert [t.annee for t in par_annee] == [2023, 2024, 2025]
    assert par_annee[1].taux_reprise == 0.8 and par_annee[1].issue_connue == 10 and par_annee[1].plantations == 3
    assert par_annee[2].taux_reprise is None and par_annee[2].en_garantie == 30
    assert ensemble.annee is None and ensemble.vegetaux == 45 and ensemble.taux_reprise == round(13 / 15, 4)
    assert taux_de_reprise([])[1].taux_reprise is None


def test_garantie_et_date_effective():
    assert fin_garantie_par_defaut(date(2024, 2, 29)) == date(2025, 2, 28)
    assert fin_garantie_par_defaut(J) == date(2027, 7, 15)
    assert garantie_a_constater(EN_GARANTIE, J - timedelta(days=1), J) is True
    assert garantie_a_constater(EN_GARANTIE, J, J) is False
    assert garantie_a_constater(REPRISE, J - timedelta(days=1), J) is False
    assert date_plantation_effective(date(2020, 1, 1), date(2026, 1, 1)) == date(2020, 1, 1)
    assert date_plantation_effective(None, date(2026, 1, 1)) == date(2026, 1, 1)
    assert date_plantation_effective(None, None) is None


def test_droits_sur_les_champs_d_une_plantation():
    assert champs_plantation_interdits(ADMIN, {"nombre", "statut"}) == set()
    assert champs_plantation_interdits(GESTIONNAIRE, {"nombre"}) == set()
    assert champs_plantation_interdits(TECHNICIEN, {"statut"}) == set()
    assert champs_plantation_interdits(TECHNICIEN, {"statut", "notes"}) == {"notes"}
    assert champs_plantation_interdits(LECTEUR, {"statut"}) == {"statut"}


# --- Plantations : API ---------------------------------------------------------------------------

def plantation(client, headers, espace_id: int, **champs):
    payload = {"espece_libelle": "Tilia cordata", "nombre": 10,
               "date_plantation": (aujourd_hui() - timedelta(days=100)).isoformat(), **champs}
    return client.post(f"{API}/espaces-verts/{espace_id}/plantations", json=payload, headers=headers)


def test_crud_plantation(client):
    alice = creer_compte(client)
    espace = creer_espace(client, alice)
    r = plantation(client, alice, espace["id"], date_plantation="2026-03-10", notes="Fosse de 9 m³")
    assert r.status_code == 201, r.text
    cree = r.json()
    assert (cree["fin_garantie"], cree["statut"], cree["garantie_a_constater"]) == ("2027-03-10", EN_GARANTIE, False)
    base = f"{API}/espaces-verts/{espace['id']}/plantations"
    assert [p["id"] for p in client.get(base, headers=alice).json()] == [cree["id"]]
    assert client.get(f"{base}/{cree['id']}", headers=alice).json()["notes"] == "Fosse de 9 m³"

    r = client.put(f"{base}/{cree['id']}", json={"statut": REPRISE, "nombre": 9}, headers=alice)
    assert r.status_code == 200 and (r.json()["statut"], r.json()["nombre"]) == (REPRISE, 9)
    r = client.put(f"{base}/{cree['id']}", json={"fin_garantie": "2026-01-01"}, headers=alice)
    assert r.status_code == 422                                  # avant la plantation
    assert client.get(f"{base}/{cree['id']}", headers=alice).json()["fin_garantie"] == "2027-03-10"

    assert client.delete(f"{base}/{cree['id']}", headers=alice).status_code == 204
    assert client.get(base, headers=alice).json() == []
    assert client.get(f"{base}/{cree['id']}", headers=alice).status_code == 404


def test_garantie_echue_a_constater(client):
    alice = creer_compte(client)
    espace = creer_espace(client, alice)
    r = plantation(client, alice, espace["id"], date_plantation=(aujourd_hui() - timedelta(days=500)).isoformat())
    assert r.json()["garantie_a_constater"] is True


@pytest.mark.parametrize("champs", [
    {"date_plantation": "2026-05-01", "fin_garantie": "2026-04-01"},   # garantie avant plantation
    {"nombre": 0},
    {"espece_libelle": "   "},
    {"statut": "morte"},
    {"couleur": "vert"},                                               # champ inconnu
    {"date_plantation": (date.today() + timedelta(days=30)).isoformat()},   # plantation future
    {"notes": "x" * 2001},
])
def test_plantation_invalide_refusee(client, champs):
    alice = creer_compte(client)
    espace = creer_espace(client, alice)
    assert plantation(client, alice, espace["id"], **champs).status_code == 422


@pytest.mark.parametrize("champs", [{"statut": None}, {"nombre": None}, {"espece_libelle": None},
                                    {"date_plantation": None}])
def test_champ_obligatoire_non_vidable(client, champs):
    alice = creer_compte(client)
    espace = creer_espace(client, alice)
    cree = plantation(client, alice, espace["id"]).json()
    r = client.put(f"{API}/espaces-verts/{espace['id']}/plantations/{cree['id']}", json=champs, headers=alice)
    assert r.status_code == 422


def test_droits_plantations(client, db):
    alice = creer_compte(client)
    espace = creer_espace(client, alice)
    cree = plantation(client, alice, espace["id"]).json()
    base = f"{API}/espaces-verts/{espace['id']}/plantations"
    tech = ajouter_membre(client, db, alice, "tech@example.com", TECHNICIEN)
    elu = ajouter_membre(client, db, alice, "elu@example.com", LECTEUR)
    gest = ajouter_membre(client, db, alice, "gest@example.com", GESTIONNAIRE)

    # Lecture : tout membre
    for entetes in (tech, elu, gest):
        assert client.get(base, headers=entetes).status_code == 200
    assert client.get(f"{API}/plantations/taux-reprise", headers=elu).status_code == 200
    # Technicien : constate le statut, rien d'autre
    r = client.put(f"{base}/{cree['id']}", json={"statut": ECHEC}, headers=tech)
    assert r.status_code == 200 and r.json()["statut"] == ECHEC
    r = client.put(f"{base}/{cree['id']}", json={"statut": REPRISE, "nombre": 3}, headers=tech)
    assert r.status_code == 403 and "nombre" in r.json()["detail"]
    assert client.get(f"{base}/{cree['id']}", headers=alice).json()["statut"] == ECHEC   # rien d'appliqué
    assert plantation(client, tech, espace["id"]).status_code == 403
    assert client.delete(f"{base}/{cree['id']}", headers=tech).status_code == 403
    # Lecteur : consultation seule
    assert client.put(f"{base}/{cree['id']}", json={"statut": REPRISE}, headers=elu).status_code == 403
    assert plantation(client, elu, espace["id"]).status_code == 403
    # Gestionnaire : écriture complète
    assert plantation(client, gest, espace["id"]).status_code == 201
    assert client.put(f"{base}/{cree['id']}", json={"nombre": 4}, headers=gest).status_code == 200
    assert client.delete(f"{base}/{cree['id']}", headers=gest).status_code == 204
    # Non connecté
    client.cookies.clear()
    assert client.get(base).status_code == 401


def test_plantations_isolees_entre_organisations(client):
    alice = creer_compte(client)
    bob = creer_compte(client, "bob@example.com")
    espace = creer_espace(client, alice)
    cree = plantation(client, alice, espace["id"]).json()
    base = f"{API}/espaces-verts/{espace['id']}/plantations"
    assert client.get(base, headers=bob).status_code == 404
    assert client.get(f"{base}/{cree['id']}", headers=bob).status_code == 404
    assert plantation(client, bob, espace["id"]).status_code == 404
    assert client.put(f"{base}/{cree['id']}", json={"statut": ECHEC}, headers=bob).status_code == 404
    assert client.delete(f"{base}/{cree['id']}", headers=bob).status_code == 404
    assert client.get(f"{API}/plantations/", headers=bob).json() == []
    assert client.get(f"{API}/plantations/taux-reprise", headers=bob).json()["ensemble"]["vegetaux"] == 0
    # Plantation d'un espace de Bob demandée via l'espace d'Alice : introuvable
    espace_bob = creer_espace(client, bob, nom="Square Bob")
    autre = plantation(client, bob, espace_bob["id"]).json()
    assert client.get(f"{base}/{autre['id']}", headers=alice).status_code == 404
    assert client.get(f"{base}/{cree['id']}", headers=alice).status_code == 200


def test_liste_de_l_organisation_et_taux_de_reprise(client):
    alice = creer_compte(client)
    parc = creer_espace(client, alice, nom="Parc")
    square = creer_espace(client, alice, nom="Square", latitude=45.1)
    plantation(client, alice, parc["id"], date_plantation="2024-11-15", nombre=8, statut=REPRISE)
    plantation(client, alice, parc["id"], date_plantation="2024-12-01", nombre=2, statut=ECHEC)
    plantation(client, alice, square["id"], date_plantation="2025-11-20", nombre=20)

    toutes = client.get(f"{API}/plantations/", headers=alice).json()
    assert [(p["espace_nom"], p["nombre"]) for p in toutes] == [("Square", 20), ("Parc", 2), ("Parc", 8)]
    assert [p["nombre"] for p in client.get(f"{API}/plantations/?statut=echec", headers=alice).json()] == [2]
    assert client.get(f"{API}/plantations/?statut=morte", headers=alice).status_code == 422

    taux = client.get(f"{API}/plantations/taux-reprise", headers=alice).json()
    assert [(t["annee"], t["taux_reprise"]) for t in taux["par_annee"]] == [(2024, 0.8), (2025, None)]
    assert taux["par_annee"][1]["en_garantie"] == 20
    assert taux["ensemble"]["vegetaux"] == 30 and taux["ensemble"]["taux_reprise"] == 0.8
    assert "issue est connue" in taux["methode"]


def test_plantation_recente_ouvre_la_derogation_sans_date_propre(client, db):
    alice = creer_compte(client)
    espace = creer_espace(client, alice)
    poser_niveau(db, espace["id"], "crise", aujourd_hui() - timedelta(days=1))
    arroser = {"espace_id": espace["id"], "type": "arrosage", "statut": "terminee", "volume_eau_l": 200,
               "realisee_le": hier_a(20)}
    assert client.post(f"{API}/interventions/", json=arroser, headers=alice).status_code == 409
    # Plantation en échec : plus en place, pas de dérogation
    plantation(client, alice, espace["id"], statut=ECHEC)
    assert client.post(f"{API}/interventions/", json=arroser, headers=alice).status_code == 409
    plantation(client, alice, espace["id"], date_plantation=(aujourd_hui() - timedelta(days=1500)).isoformat())
    assert client.post(f"{API}/interventions/", json=arroser, headers=alice).status_code == 409   # trop ancienne
    recente = (aujourd_hui() - timedelta(days=200)).isoformat()
    plantation(client, alice, espace["id"], date_plantation=recente)
    assert client.get(f"{API}/espaces-verts/{espace['id']}", headers=alice).json()["date_derniere_plantation"] == \
        recente
    r = client.post(f"{API}/interventions/", json=arroser, headers=alice)
    assert r.status_code == 201, r.text
    assert r.json()["secheresse_derogation"] == "Jeune plantation de moins de 2 ans"
    # Priorité « jeunes plantations » sur l'état sécheresse et le tableau de bord (vue allégée)
    etat = client.get(f"{API}/secheresse/etat", headers=alice).json()["espaces"][0]
    assert etat["priorite_secheresse"] == 1 and etat["derogation"] == "Jeune plantation de moins de 2 ans"
    lecture = client.get(f"{API}/capteurs/dashboard", headers=alice).json()["capteurs"][0]
    assert lecture["secheresse"]["priorite_secheresse"] == 1


def test_date_propre_de_l_espace_reste_prioritaire(client, db):
    alice = creer_compte(client)
    ancienne = (aujourd_hui() - timedelta(days=2000)).isoformat()
    espace = creer_espace(client, alice, date_plantation=ancienne)
    plantation(client, alice, espace["id"], date_plantation=(aujourd_hui() - timedelta(days=30)).isoformat())
    poser_niveau(db, espace["id"], "crise", aujourd_hui() - timedelta(days=1))
    r = client.post(f"{API}/interventions/", json={"espace_id": espace["id"], "type": "arrosage",
                                                   "statut": "terminee", "volume_eau_l": 200,
                                                   "realisee_le": hier_a(20)}, headers=alice)
    assert r.status_code == 409


def test_parametres_de_tournee_valides_a_l_ecriture(client):
    alice = creer_compte(client)
    for invalides in ({"depot_lat": 45.0}, {"depot_lat": 91, "depot_lon": 4}, {"capacite_citerne_l": 0},
                      {"capacite_citerne_l": "beaucoup"}, {"depot_lat": True, "depot_lon": 4.0}):
        r = client.put(f"{API}/organisations/moi", json={"parametres": invalides}, headers=alice)
        assert r.status_code == 422, invalides
    valides = {"depot_lat": 45.0, "depot_lon": 4.0, "capacite_citerne_l": 8000}
    r = client.put(f"{API}/organisations/moi", json={"parametres": valides}, headers=alice)
    assert r.status_code == 200 and r.json()["parametres"] == valides


# --- Tournée : API -------------------------------------------------------------------------------

def definir_parametres(client, headers, **parametres) -> None:
    r = client.put(f"{API}/organisations/moi", json={"parametres": parametres}, headers=headers)
    assert r.status_code == 200, r.text


def tournee(client, headers, **params):
    r = client.get(f"{API}/tournees/aujourdhui", params=params, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def arrets(corps: dict) -> list[dict]:
    return [a for rotation in corps["rotations"] for a in rotation["arrets"]]


def test_tournee_plus_proche_voisin_depuis_le_depot(client, db):
    alice = creer_compte(client)
    definir_parametres(client, alice, depot_lat=45.0, depot_lon=4.0)
    a = espace_avec_bilan(client, db, alice, 30.0, nom="A", latitude=45.0, longitude=4.10, ville="Lyon")
    b = espace_avec_bilan(client, db, alice, 30.0, nom="B", latitude=45.0, longitude=4.30)
    c = espace_avec_bilan(client, db, alice, 30.0, nom="C", latitude=45.0, longitude=4.05)
    espace_avec_bilan(client, db, alice, 0.0, nom="Plein", latitude=45.0, longitude=4.01)   # rien à faire

    corps = tournee(client, alice)
    assert corps["source_depart"] == "depot" and corps["depart"] == {"latitude": 45.0, "longitude": 4.0}
    assert [s["espace_id"] for s in arrets(corps)] == [c["id"], a["id"], b["id"]]
    premier = arrets(corps)[0]
    # Dose du jour : épuisement 30 mm × 100 m² / efficacité 0,75
    assert (premier["litres"], premier["mm"], premier["statut_hydrique"]) == (4000, 30.0, "A surveiller")
    assert premier["criticite"] == A_FAIRE_PLUS_TARD and premier["date_limite"] == \
        (aujourd_hui() + timedelta(days=1)).isoformat()
    assert premier["distance_depuis_precedent_km"] == pytest.approx(haversine_km(Point(45, 4), Point(45, 4.05)),
                                                                    abs=0.01)
    assert arrets(corps)[1]["ville"] == "Lyon"
    assert corps["nb_arrets"] == 3 and corps["volume_total_l"] == 12000 and corps["capacite_citerne_l"] is None
    assert len(corps["rotations"]) == 1 and corps["rotations"][0]["retour_depot_km"] > 0
    assert corps["exclus"] == [] and corps["faits"] == []
    assert any("VigiEau inconnu" in m for m in corps["avertissements"])


def test_tournee_decoupee_en_rotations_de_citerne(client, db):
    alice = creer_compte(client)
    definir_parametres(client, alice, depot_lat=45.0, depot_lon=4.0, capacite_citerne_l=9000)
    a = espace_avec_bilan(client, db, alice, 30.0, nom="A", latitude=45.0, longitude=4.10)
    b = espace_avec_bilan(client, db, alice, 30.0, nom="B", latitude=45.0, longitude=4.30)
    c = espace_avec_bilan(client, db, alice, 33.0, nom="C", latitude=45.0, longitude=4.05)

    corps = tournee(client, alice)
    # C, à arroser aujourd'hui, est le plus critique : premier plein avec A ; B dans le second
    assert [[s["espace_id"] for s in r["arrets"]] for r in corps["rotations"]] == [[c["id"], a["id"]], [b["id"]]]
    assert arrets(corps)[0]["criticite"] == A_FAIRE_AUJOURD_HUI
    assert [r["volume_l"] for r in corps["rotations"]] == [8400, 4000]
    assert corps["capacite_citerne_l"] == 9000 and corps["volume_total_l"] == 12400
    # Capacité passée en paramètre : prioritaire sur celle de l'organisation
    corps = tournee(client, alice, capacite_citerne_l=3000)
    assert len(corps["rotations"]) == 3 and all(s["depasse_citerne"] for s in arrets(corps))
    assert arrets(corps)[0]["pleins_necessaires"] == 2              # 4 400 L pour 3 000 L
    assert sum("plus que la citerne" in m for m in corps["avertissements"]) == 3
    assert client.get(f"{API}/tournees/aujourdhui?capacite_citerne_l=0", headers=alice).status_code == 422


def test_tournee_sans_depot_part_de_l_arret_le_plus_prioritaire(client, db):
    alice = creer_compte(client)
    loin = espace_avec_bilan(client, db, alice, 30.0, nom="Loin", latitude=45.0, longitude=4.50)
    jeune = espace_avec_bilan(client, db, alice, 30.0, nom="Jeune", latitude=45.0, longitude=4.0)
    plantation(client, alice, jeune["id"])
    corps = tournee(client, alice)
    assert corps["source_depart"] == "premier_arret" and corps["depart"] is None
    assert [s["espace_id"] for s in arrets(corps)] == [jeune["id"], loin["id"]]
    assert arrets(corps)[0]["priorite_secheresse"] == 1 and arrets(corps)[0]["distance_depuis_precedent_km"] == 0
    assert any("Aucun dépôt" in m for m in corps["avertissements"])


def test_tournee_respecte_les_restrictions(client, db):
    alice = creer_compte(client)
    crise = espace_avec_bilan(client, db, alice, 30.0, nom="Crise", latitude=45.0, longitude=4.1)
    alerte = espace_avec_bilan(client, db, alice, 30.0, nom="Alerte", latitude=45.0, longitude=4.2)
    jeune = espace_avec_bilan(client, db, alice, 30.0, nom="Jeune en crise", latitude=45.0, longitude=4.3,
                              date_plantation=(aujourd_hui() - timedelta(days=100)).isoformat())
    poser_niveau(db, crise["id"], "crise")
    poser_niveau(db, alerte["id"], "alerte")
    poser_niveau(db, jeune["id"], "crise")

    corps = tournee(client, alice)
    assert [e["espace_id"] for e in corps["exclus"]] == [crise["id"]]
    assert corps["exclus"][0]["motif"].startswith("Arrosage interdit : niveau crise")
    par_id = {s["espace_id"]: s for s in arrets(corps)}
    assert set(par_id) == {alerte["id"], jeune["id"]}
    assert par_id[alerte["id"]]["plage_interdite"] == "11:00–18:00" and par_id[alerte["id"]]["derogation"] is None
    assert par_id[jeune["id"]]["derogation"] == "Jeune plantation de moins de 2 ans"
    assert par_id[jeune["id"]]["niveau_secheresse"] == "crise" and par_id[jeune["id"]]["priorite_secheresse"] == 1
    assert "hors 11 h–18 h" in par_id[alerte["id"]]["motif"]


def test_tournee_espace_critique_sans_prevision(client, db, meteo):
    alice = creer_compte(client)
    critique = espace_avec_bilan(client, db, alice, 40.0, nom="Critique")
    db.query(BilanHydriqueJournalier).update({"statut_hydrique": "Critique"})
    db.commit()
    espace_avec_bilan(client, db, alice, 30.0, nom="À prévoir", latitude=45.5)   # sans prévision : ignoré
    meteo.prevision_disponible = False
    corps = tournee(client, alice)
    assert [s["espace_id"] for s in arrets(corps)] == [critique["id"]]
    seul = arrets(corps)[0]
    assert seul["criticite"] == CRITIQUE_AUJOURD_HUI and seul["motif"].startswith("Réserve critique")
    assert seul["litres"] == round(40 * 100 / 0.75) and seul["date_limite"] == aujourd_hui().isoformat()
    assert any("Prévision indisponible pour 2 espace(s)" in m for m in corps["avertissements"])


def test_tournee_surface_inconnue(client, db):
    alice = creer_compte(client)
    espace = espace_avec_bilan(client, db, alice, 30.0)
    db.execute(text("UPDATE espaces_verts SET surface_m2 = NULL WHERE id = :e"), {"e": espace["id"]})
    db.commit()
    corps = tournee(client, alice)
    assert arrets(corps)[0]["litres"] is None and arrets(corps)[0]["mm"] == 30.0
    assert corps["volume_total_l"] == 0 and any("sans volume" in m for m in corps["avertissements"])


def test_marquer_un_arret_fait(client, db, meteo):
    alice = creer_compte(client)
    tech = ajouter_membre(client, db, alice, "tech@example.com", TECHNICIEN)
    espace = espace_avec_bilan(client, db, alice, 30.0, nom="Square fait")
    autre = espace_avec_bilan(client, db, alice, 30.0, nom="Square restant", latitude=45.3)
    stop = next(s for s in arrets(tournee(client, tech)) if s["espace_id"] == espace["id"])

    r = client.post(f"{API}/tournees/aujourdhui/arrets/{espace['id']}/fait",
                    json={"volume_eau_l": stop["litres"]}, headers=tech)
    assert r.status_code == 201, r.text
    fait = r.json()
    assert (fait["type"], fait["statut"], fait["volume_eau_l"]) == ("arrosage", "terminee", 4000)
    assert fait["arrosage_compte_mm"] == 40 and fait["description"].startswith("Tournée d'arrosage du ")
    assert fait["secheresse_niveau"] == "aucune"        # niveau relevé à la demande, registre figé
    tech_id = client.get(f"{API}/users/me", headers=tech).json()["id"]
    assert fait["realisee_par"] == tech_id

    corps = tournee(client, tech)
    assert [(f["espace_id"], f["volume_l"], f["intervention_id"]) for f in corps["faits"]] == [
        (espace["id"], 4000, fait["id"])]
    # Réserve remplie par l'arrosage compté : l'espace sort de la tournée, l'autre reste
    assert [s["espace_id"] for s in arrets(corps)] == [autre["id"]]


def test_arret_fait_controles(client, db):
    alice = creer_compte(client)
    espace = espace_avec_bilan(client, db, alice, 30.0)
    url = f"{API}/tournees/aujourdhui/arrets/{espace['id']}/fait"
    assert client.post(url, json={"volume_eau_l": 0}, headers=alice).status_code == 422
    assert client.post(url, json={}, headers=alice).status_code == 422
    assert client.post(f"{API}/tournees/aujourdhui/arrets/999999/fait", json={"volume_eau_l": 10},
                       headers=alice).status_code == 404
    poser_niveau(db, espace["id"], "crise")
    r = client.post(url, json={"volume_eau_l": 100}, headers=alice)
    assert r.status_code == 409 and "crise" in r.json()["detail"]
    assert db.query(Intervention).count() == 0


def test_tournee_droits(client, db):
    alice = creer_compte(client)
    espace = espace_avec_bilan(client, db, alice, 30.0)
    elu = ajouter_membre(client, db, alice, "elu@example.com", LECTEUR)
    gest = ajouter_membre(client, db, alice, "gest@example.com", GESTIONNAIRE)
    tech = ajouter_membre(client, db, alice, "tech@example.com", TECHNICIEN)
    assert client.get(f"{API}/tournees/aujourdhui", headers=elu).status_code == 403
    assert client.post(f"{API}/tournees/aujourdhui/arrets/{espace['id']}/fait", json={"volume_eau_l": 10},
                       headers=elu).status_code == 403
    for entetes in (tech, gest, alice):
        assert client.get(f"{API}/tournees/aujourdhui", headers=entetes).status_code == 200
    client.cookies.clear()
    assert client.get(f"{API}/tournees/aujourdhui").status_code == 401


def test_tournee_isolee_entre_organisations(client, db):
    alice = creer_compte(client)
    bob = creer_compte(client, "bob@example.com")
    espace = espace_avec_bilan(client, db, alice, 30.0)
    client.post(f"{API}/interventions/", json={"espace_id": espace["id"], "type": "arrosage", "statut": "terminee",
                                               "volume_eau_l": 100}, headers=alice)
    corps = tournee(client, bob)
    assert corps["rotations"] == [] and corps["faits"] == [] and corps["nb_arrets"] == 0
    assert client.post(f"{API}/tournees/aujourdhui/arrets/{espace['id']}/fait", json={"volume_eau_l": 10},
                       headers=bob).status_code == 404
    assert len(tournee(client, alice)["faits"]) == 1


def test_contrat_openapi_tournees_et_plantations(client):
    chemins = client.get("/openapi.json").json()["paths"]
    for chemin in ("/api/v1/tournees/aujourdhui", "/api/v1/tournees/aujourdhui/arrets/{espace_id}/fait",
                   "/api/v1/espaces-verts/{espace_id}/plantations", "/api/v1/plantations/taux-reprise"):
        assert chemin in chemins


# --- Migration ----------------------------------------------------------------------------------

def test_migration_plantations_conserve_les_donnees(monkeypatch):
    url = f"sqlite:///{os.path.join(tempfile.mkdtemp(), 'plantations.db')}"
    config = config_alembic(monkeypatch, url)
    command.upgrade(config, "0006_mode_secheresse")
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO organisations (id, nom, slug) VALUES (1, 'Ville', 'ville')"))
        conn.execute(text("INSERT INTO espaces_verts (id, nom, latitude, longitude, organisation_id, "
                          "date_plantation) VALUES (10, 'Parc', 45.7, 4.8, 1, '2025-03-01')"))

    command.upgrade(config, "head")
    with engine.begin() as conn:
        assert conn.execute(text("SELECT date_plantation FROM espaces_verts")).scalar() == "2025-03-01"
        assert conn.execute(text("SELECT COUNT(*) FROM plantations")).scalar() == 0
        conn.execute(text("INSERT INTO plantations (espace_id, espece_libelle, date_plantation, fin_garantie) "
                          "VALUES (10, 'Acer campestre', '2026-03-01', '2027-03-01')"))
        assert conn.execute(text("SELECT statut, nombre FROM plantations")).one() == ("en_garantie", 1)
        for invalide in ("statut = 'morte'", "nombre = 0", "fin_garantie = '2025-01-01'"):
            with pytest.raises(IntegrityError), conn.begin_nested():
                conn.execute(text(f"UPDATE plantations SET {invalide}"))  # noqa: S608 (valeurs de test)

    command.downgrade(config, "0006_mode_secheresse")
    with engine.begin() as conn:
        assert conn.execute(text("SELECT date_plantation FROM espaces_verts")).scalar() == "2025-03-01"
    engine.dispose()
