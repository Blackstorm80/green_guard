"""Priorités canicule (sensibilité d'usage, vigilance J..J+2, tri de la tournée et du mode sécheresse, tableau de
bord, prévision) et simulateur de conversion des plantations (chiffres, ET0 de référence, droits, isolation)."""
import os
import tempfile
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from domain.logic.canicule import (
    SEUIL_CANICULE_DEFAUT_C,
    detecter_canicule,
    episode_de_chaleur,
    erreurs_parametres_canicule,
    est_sensible,
    prioritaire_canicule,
    seuil_canicule,
    texte_canicule,
)
from domain.logic.conversion import (
    COUVERTS,
    ET0_ANNUELLE_DEFAUT_MM,
    GAZON,
    MASSIF_SEC,
    PAILLAGE_ARBUSTIF,
    PRAIRIE,
    SOURCE_BILANS,
    SOURCE_DEFAUT,
    besoin_annuel,
    erreurs_parametres_conversion,
    et0_annuelle_de_reference,
    et0_annuelle_par_defaut,
    simuler_conversion,
)
from domain.logic.fao56 import VERSION_MODELE
from domain.logic.prevision import EtatHydrique, prevoir
from domain.logic.secheresse import PRIORITE_CANICULE, ReglesSecheresse, priorite_secheresse
from domain.models import BilanHydriqueJournalier
from domain.ports.meteo import PrevisionJournaliere
from infrastructure.services import meteo_open_meteo
from infrastructure.services.meteo_open_meteo import OpenMeteoService
from tests.conftest import ajouter_membre, creer_compte, creer_espace
from tests.test_migrations import config_alembic
from tests.test_plantations_tournees import arrets, definir_parametres, plantation, tournee
from tests.test_prevision import ReponseFictive, reponse_prevision
from tests.test_secheresse import aujourd_hui, espace_avec_bilan

API = "/api/v1"
J = date(2026, 7, 13)   # un lundi


def jours_chauds(temperatures: dict[int, float | None], debut: date = J) -> list[SimpleNamespace]:
    return [SimpleNamespace(jour=debut + timedelta(days=i), temperature_max_c=temperatures.get(i)) for i in range(8)]


# --- Canicule : domaine pur ----------------------------------------------------------------------

def test_sensibilites():
    assert not est_sensible("aucune") and not est_sensible(None) and not est_sensible("inconnue")
    assert all(est_sensible(s) for s in ("ecole", "creche", "ehpad", "hopital", "autre"))


def test_vigilance_sur_j_a_j_plus_2_seulement():
    assert detecter_canicule(jours_chauds({0: 30, 1: 32.9, 2: 31}), J) is None
    assert detecter_canicule(jours_chauds({3: 40, 5: 41}), J) is None          # au-delà de J+2 : ignoré
    assert detecter_canicule(jours_chauds({}), J) is None                      # températures inconnues
    vigilance = detecter_canicule(jours_chauds({0: 31, 1: 33.0, 2: 36.4, 3: 39}), J)
    assert vigilance.jour == J + timedelta(days=1)                             # seuil atteint (≥)
    assert vigilance.jours == (J + timedelta(days=1), J + timedelta(days=2))
    assert (vigilance.temperature_max_c, vigilance.jour_le_plus_chaud) == (36.4, J + timedelta(days=2))
    assert vigilance.seuil_c == SEUIL_CANICULE_DEFAUT_C
    # Égalité de maximum : le jour le plus proche
    assert detecter_canicule(jours_chauds({1: 35, 2: 35}), J).jour_le_plus_chaud == J + timedelta(days=1)
    # Seuil de l'organisation
    assert detecter_canicule(jours_chauds({0: 35}), J, seuil_c=36) is None
    assert detecter_canicule(jours_chauds({0: 30}), J, seuil_c=30).jour == J


def test_texte_et_synthese_de_l_episode():
    demain = detecter_canicule(jours_chauds({1: 34.5}), J)
    assert texte_canicule(demain, J) == "Épisode de chaleur prévu : 34,5 °C attendus demain (seuil 33 °C)."
    assert "aujourd'hui" in texte_canicule(detecter_canicule(jours_chauds({0: 35}), J), J)
    assert "le mercredi 15 juillet" in texte_canicule(detecter_canicule(jours_chauds({2: 35}), J), J)
    autre = detecter_canicule(jours_chauds({0: 33, 2: 38}), J)
    episode = episode_de_chaleur([demain, autre])
    assert episode.jour == J and episode.temperature_max_c == 38 and episode.jour_le_plus_chaud == J + timedelta(2)
    assert episode.jours == (J, J + timedelta(days=1), J + timedelta(days=2))
    assert episode_de_chaleur([]) is None


def test_priorite_canicule_passe_avant_les_jeunes_plantations():
    regles = ReglesSecheresse()
    vigilance = detecter_canicule(jours_chauds({0: 35}), J)
    assert prioritaire_canicule("ecole", vigilance) and not prioritaire_canicule("aucune", vigilance)
    assert not prioritaire_canicule("ecole", None)
    jeune = J - timedelta(days=100)
    assert priorite_secheresse("Square", jeune, J, regles) == 1
    assert priorite_secheresse("Square", jeune, J, regles, prioritaire_canicule=True) == PRIORITE_CANICULE == 0


@pytest.mark.parametrize("parametres, seuil", [
    (None, 33.0), ({}, 33.0), ({"seuil_canicule_c": 35}, 35.0), ({"seuil_canicule_c": "chaud"}, 33.0),
    ({"seuil_canicule_c": 80}, 33.0), ({"seuil_canicule_c": True}, 33.0), ([], 33.0),
])
def test_seuil_de_l_organisation(parametres, seuil):
    assert seuil_canicule(parametres) == seuil


def test_seuil_valide_a_l_ecriture():
    assert erreurs_parametres_canicule({}) == [] and erreurs_parametres_canicule({"seuil_canicule_c": 25}) == []
    for invalide in (24.9, 45.1, "35", True, float("nan")):
        assert erreurs_parametres_canicule({"seuil_canicule_c": invalide}), invalide


def test_projection_porte_la_temperature_maximale():
    previsions = [PrevisionJournaliere(J + timedelta(days=i), 5.0, 0.0, 0.0, temperature_max_c=30.0 + i)
                  for i in range(8)]
    p = prevoir(EtatHydrique(date=J, epuisement_mm=10, taw_mm=46.5, et0_mm=5, pluie_mm=0), previsions, J)
    assert [j.temperature_max_c for j in p.jours] == [30.0 + i for i in range(8)]   # J (bilan) compris


# --- Simulateur de conversion : domaine pur -------------------------------------------------------

def test_coefficients_des_couverts():
    assert {c: COUVERTS[c].kl for c in COUVERTS} == {GAZON: 0.8, PRAIRIE: 0.4, MASSIF_SEC: 0.3,
                                                    PAILLAGE_ARBUSTIF: 0.35}


def test_et0_annuelle_des_bilans_ou_par_defaut():
    bilans = et0_annuelle_de_reference(660.0, 330)
    assert bilans.source == SOURCE_BILANS and bilans.valeur_mm == pytest.approx(730.0)   # 660 × 365 / 330
    assert et0_annuelle_de_reference(1100.0, 365).valeur_mm == pytest.approx(1100.0)
    limite = et0_annuelle_de_reference(600.0, 300)
    assert limite.source == SOURCE_BILANS and limite.valeur_mm == pytest.approx(730.0)
    defaut = et0_annuelle_de_reference(598.0, 299)
    assert defaut.source == SOURCE_DEFAUT and defaut.valeur_mm == ET0_ANNUELLE_DEFAUT_MM == 750
    assert defaut.jours_bilans == 299 and "750 mm/an" in defaut.methode
    assert et0_annuelle_de_reference(0.0, 0, defaut_mm=900).valeur_mm == 900


def test_gazon_vers_prairie_chiffre():
    """ET0 750 mm, 1 000 m² en aspersion (0,75) : gazon 600 mm → 800 m³ ; prairie 300 mm → 400 m³."""
    et0 = et0_annuelle_de_reference(0, 0)
    s = simuler_conversion("Parc Nord", 0.8, COUVERTS[PRAIRIE], et0, 1000, 0.75, 3.5, eau_payante=True)
    assert (s.actuel.mm, s.actuel.m3) == (pytest.approx(600), pytest.approx(800))
    assert (s.apres.mm, s.apres.m3) == (pytest.approx(300), pytest.approx(400))
    assert s.economie_mm == pytest.approx(300) and s.economie_m3 == pytest.approx(400)
    assert s.economie_eur == pytest.approx(1400) and s.economie_pct == pytest.approx(50)
    assert s.texte == ("Convertir « Parc Nord » (KL 0,8) en prairie, fauche tardive (KL 0,4) économiserait environ "
                       "400 m³ d'eau par an (50 % du besoin), soit environ 1 400 € par an (au prix de 3,50 €/m³).")
    assert any("ET0 annuelle par défaut" in a for a in s.avertissements)


def test_massif_sec_et_paillage_avec_goutte_a_goutte():
    et0 = et0_annuelle_de_reference(730.0, 365)
    massif = simuler_conversion("Square", 0.8, COUVERTS[MASSIF_SEC], et0, 500, 0.9, 4.0, eau_payante=True)
    # 730 × 0,8 × 500 / 0,9 / 1 000 = 324,4 m³ ; 730 × 0,3 × 500 / 0,9 / 1 000 = 121,7 m³
    assert massif.actuel.m3 == pytest.approx(324.44, abs=0.01) and massif.apres.m3 == pytest.approx(121.67, abs=0.01)
    assert massif.economie_m3 == pytest.approx(202.78, abs=0.01) and massif.economie_pct == pytest.approx(62.5)
    assert massif.economie_eur == pytest.approx(811.1, abs=0.1)
    assert massif.avertissements == ()
    paillage = simuler_conversion("Square", 0.8, COUVERTS[PAILLAGE_ARBUSTIF], et0, 500, 0.9, 4.0, eau_payante=True)
    assert paillage.economie_pct == pytest.approx(56.25)


def test_conversion_cas_limites():
    et0 = et0_annuelle_de_reference(0, 0)
    sans_surface = simuler_conversion("Talus", 0.8, COUVERTS[PRAIRIE], et0, None, 0.75, 3.5, eau_payante=True)
    assert sans_surface.economie_m3 is None and sans_surface.economie_eur is None
    assert sans_surface.economie_mm == pytest.approx(300) and sans_surface.actuel.m3 is None
    assert "300 mm d'arrosage par an" in sans_surface.texte
    assert any("Surface de l'espace inconnue" in a for a in sans_surface.avertissements)
    forage = simuler_conversion("Parc", 0.8, COUVERTS[PRAIRIE], et0, 1000, 0.75, 3.5, eau_payante=False)
    assert forage.economie_m3 == pytest.approx(400) and forage.economie_eur == 0
    assert "€" not in forage.texte and any("non chiffrée en euros" in a for a in forage.avertissements)
    plus_gourmand = simuler_conversion("Massif", 0.3, COUVERTS[GAZON], et0, 100, 0.75, 3.5, eau_payante=True)
    assert plus_gourmand.economie_m3 < 0 and plus_gourmand.economie_pct == pytest.approx(-166.7, abs=0.1)
    assert "n'économiserait pas d'eau" in plus_gourmand.texte
    assert any("augmenterait le besoin" in a for a in plus_gourmand.avertissements)
    identique = simuler_conversion("Gazon", 0.8, COUVERTS[GAZON], et0, 100, 0.75, 3.5, eau_payante=True)
    assert identique.economie_m3 == 0 and any("aucune économie" in a for a in identique.avertissements)
    assert simuler_conversion("Nul", 0.0, COUVERTS[GAZON], et0, 100, 0.75, 3.5, True).economie_pct is None
    assert besoin_annuel(750, 0.8, 0, 0.75).m3 is None


def test_parametre_et0_annuelle():
    assert et0_annuelle_par_defaut(None) == 750 and et0_annuelle_par_defaut({"et0_annuelle_defaut_mm": 1100}) == 1100
    assert et0_annuelle_par_defaut({"et0_annuelle_defaut_mm": 5000}) == 750
    assert erreurs_parametres_conversion({"et0_annuelle_defaut_mm": 300}) == []
    for invalide in (299, 2001, "800", False):
        assert erreurs_parametres_conversion({"et0_annuelle_defaut_mm": invalide}), invalide


# --- Open-Meteo : température maximale ------------------------------------------------------------

@pytest.fixture(autouse=True)
def vider_cache_meteo():
    meteo_open_meteo._cache.clear()
    yield
    meteo_open_meteo._cache.clear()


def test_open_meteo_lit_la_temperature_maximale(monkeypatch):
    reponse = reponse_prevision(J)
    reponse["daily"]["temperature_2m_max"] = [31.2, 35.0, None, 99.0, "chaud", 20, 21, 22]
    monkeypatch.setattr(meteo_open_meteo.requests, "get", lambda *a, **k: ReponseFictive(reponse))
    jours = OpenMeteoService().recuperer_prevision_journaliere(45.0, 4.0)
    # Valeur absente ou aberrante : ignorée, la prévision (ET0, pluie) reste exploitable
    assert [j.temperature_max_c for j in jours] == [31.2, 35.0, None, None, None, 20, 21, 22]
    assert jours[3].et0_mm == pytest.approx(4.3)


def test_open_meteo_sans_temperature(monkeypatch):
    monkeypatch.setattr(meteo_open_meteo.requests, "get", lambda *a, **k: ReponseFictive(reponse_prevision(J)))
    assert {j.temperature_max_c for j in OpenMeteoService().recuperer_prevision_journaliere(44.0, 4.0)} == {None}


# --- Sensibilité d'un espace : API ----------------------------------------------------------------

def test_sensibilite_saisie_et_validee(client):
    alice = creer_compte(client)
    espace = creer_espace(client, alice)
    assert espace["sensibilite"] == "aucune"
    ecole = creer_espace(client, alice, nom="Cour d'école", sensibilite="ecole")
    assert ecole["sensibilite"] == "ecole"
    r = client.put(f"{API}/espaces-verts/{espace['id']}", json={"sensibilite": "ehpad"}, headers=alice)
    assert r.status_code == 200 and r.json()["sensibilite"] == "ehpad"
    for invalide in ({"sensibilite": "piscine"}, {"sensibilite": None}):
        assert client.put(f"{API}/espaces-verts/{espace['id']}", json=invalide, headers=alice).status_code == 422
    r = client.post(f"{API}/espaces-verts/", json={"nom": "X", "latitude": 45, "longitude": 4,
                                                   "sensibilite": "Ecole"}, headers=alice)
    assert r.status_code == 422


def test_seuil_canicule_parametre_de_l_organisation(client):
    alice = creer_compte(client)
    for invalide in ({"seuil_canicule_c": 10}, {"seuil_canicule_c": "chaud"}, {"et0_annuelle_defaut_mm": 50}):
        r = client.put(f"{API}/organisations/moi", json={"parametres": invalide}, headers=alice)
        assert r.status_code == 422, invalide
    valides = {"seuil_canicule_c": 35, "et0_annuelle_defaut_mm": 1000}
    r = client.put(f"{API}/organisations/moi", json={"parametres": valides}, headers=alice)
    assert r.status_code == 200 and r.json()["parametres"] == valides


# --- Prévision ------------------------------------------------------------------------------------

def test_prevision_expose_la_temperature_et_la_vigilance(client, db, meteo):
    alice = creer_compte(client)
    banal = espace_avec_bilan(client, db, alice, 10.0, nom="Square banal")
    creche = espace_avec_bilan(client, db, alice, 10.0, nom="Jardin de la crèche", sensibilite="creche")
    corps = client.get(f"{API}/espaces-verts/{banal['id']}/prevision", headers=alice).json()
    assert corps["canicule"] is None and corps["jours"][0]["temperature_max_c"] is None

    meteo.temperatures_max = {0: 29, 1: 34.26, 2: 31}
    corps = client.get(f"{API}/espaces-verts/{banal['id']}/prevision", headers=alice).json()
    assert [j["temperature_max_c"] for j in corps["jours"][:3]] == [29, 34.3, 31]
    canicule = corps["canicule"]
    assert canicule["texte"] == "Épisode de chaleur prévu : 34,3 °C attendus demain (seuil 33 °C)."
    assert canicule["jour"] == (aujourd_hui() + timedelta(days=1)).isoformat() and canicule["seuil_c"] == 33
    assert (canicule["sensibilite"], canicule["prioritaire"]) == ("aucune", False)
    canicule = client.get(f"{API}/espaces-verts/{creche['id']}/prevision", headers=alice).json()["canicule"]
    assert (canicule["sensibilite_libelle"], canicule["prioritaire"]) == ("Crèche", True)

    definir_parametres(client, alice, seuil_canicule_c=35)
    assert client.get(f"{API}/espaces-verts/{creche['id']}/prevision", headers=alice).json()["canicule"] is None


# --- Tournée --------------------------------------------------------------------------------------

def test_tournee_sert_d_abord_les_publics_sensibles_en_canicule(client, db, meteo):
    alice = creer_compte(client)
    definir_parametres(client, alice, depot_lat=45.0, depot_lon=4.0)
    jeune = espace_avec_bilan(client, db, alice, 30.0, nom="Jeune", latitude=45.0, longitude=4.01)
    plantation(client, alice, jeune["id"])
    ecole = espace_avec_bilan(client, db, alice, 30.0, nom="École", latitude=45.0, longitude=4.30,
                              sensibilite="ecole")

    sans_chaleur = tournee(client, alice)
    assert [a["espace_id"] for a in arrets(sans_chaleur)] == [jeune["id"], ecole["id"]]
    assert sans_chaleur["canicule"] is None
    assert arrets(sans_chaleur)[1]["prioritaire_canicule"] is False
    assert arrets(sans_chaleur)[1]["sensibilite_libelle"] == "École"

    meteo.temperatures_max = {2: 36}
    corps = tournee(client, alice, capacite_citerne_l=4000)
    # Une rotation par arrêt (4 000 L chacun) : l'école, servie en premier, occupe le premier plein
    assert [[a["espace_id"] for a in r["arrets"]] for r in corps["rotations"]] == [[ecole["id"]], [jeune["id"]]]
    premier = arrets(corps)[0]
    assert (premier["priorite_secheresse"], premier["priorite_libelle"]) == (0, "Public sensible (canicule)")
    assert premier["prioritaire_canicule"] is True and premier["temperature_max_c"] == 36
    assert arrets(corps)[1]["priorite_secheresse"] == 1 and arrets(corps)[1]["prioritaire_canicule"] is False
    assert any("1 arrêt(s) fréquenté(s) par un public sensible servi(s) en premier" in m
               for m in corps["avertissements"])
    assert corps["canicule"]["espaces_concernes"] == 2
    assert [p["espace_id"] for p in corps["canicule"]["espaces_prioritaires"]] == [ecole["id"]]
    assert "public sensible" in corps["methode"]


def test_tournee_chaleur_seulement_au_point_de_l_espace(client, db, meteo):
    alice = creer_compte(client)
    froid = espace_avec_bilan(client, db, alice, 30.0, nom="EHPAD au frais", latitude=44.0, longitude=4.0,
                              sensibilite="ehpad")
    chaud = espace_avec_bilan(client, db, alice, 30.0, nom="Hôpital au chaud", latitude=45.0, longitude=4.0,
                              sensibilite="hopital")
    meteo.temperatures_max_par_point = {(45.0, 4.0): {0: 37}}
    par_id = {a["espace_id"]: a for a in arrets(tournee(client, alice))}
    assert par_id[chaud["id"]]["prioritaire_canicule"] and not par_id[froid["id"]]["prioritaire_canicule"]
    assert par_id[froid["id"]]["priorite_secheresse"] == 4


def test_tournee_meteo_indisponible_le_signale(client, db, meteo):
    alice = creer_compte(client)
    espace_avec_bilan(client, db, alice, 30.0, sensibilite="ecole")
    meteo.prevision_disponible = False
    corps = tournee(client, alice)
    assert corps["canicule"] is None
    assert any("Prévision de chaleur indisponible" in m for m in corps["avertissements"])


# --- Mode sécheresse : tri ------------------------------------------------------------------------

def test_tri_secheresse_remonte_les_espaces_sensibles(client, meteo):
    alice = creer_compte(client)
    jeune = creer_espace(client, alice, nom="A jeune", date_plantation=(aujourd_hui() - timedelta(days=30))
                         .isoformat())
    creche = creer_espace(client, alice, nom="Z crèche", sensibilite="creche")
    etat = client.get(f"{API}/secheresse/etat", headers=alice).json()
    assert [e["espace_id"] for e in etat["espaces"]] == [jeune["id"], creche["id"]]
    assert etat["canicule"] is None and etat["espaces"][1]["sensibilite"] == "creche"

    meteo.temperatures_max = {1: 35}
    etat = client.get(f"{API}/secheresse/etat", headers=alice).json()
    assert [e["espace_id"] for e in etat["espaces"]] == [creche["id"], jeune["id"]]
    assert etat["espaces"][0]["prioritaire_canicule"] is True and etat["espaces"][0]["priorite_secheresse"] == 0
    assert "Épisode de chaleur prévu : 1 espace(s)" in etat["avertissement"]
    assert etat["canicule"]["espaces_prioritaires"][0]["nom"] == "Z crèche"


def test_tri_secheresse_lu_par_l_elu(client, db, meteo):
    alice = creer_compte(client)
    creer_espace(client, alice, nom="Crèche", sensibilite="creche")
    elu = ajouter_membre(client, db, alice, "elu@example.com", "lecteur")
    meteo.temperatures_max = {0: 35}
    etat = client.get(f"{API}/secheresse/etat", headers=elu).json()
    assert etat["espaces"][0]["prioritaire_canicule"] is True


def test_tri_secheresse_sans_espace_sensible_n_interroge_pas_la_meteo(client, meteo):
    alice = creer_compte(client)
    creer_espace(client, alice)
    assert client.get(f"{API}/secheresse/etat", headers=alice).status_code == 200
    assert meteo.appels_prevision == []


def test_tri_secheresse_meteo_indisponible(client, meteo):
    alice = creer_compte(client)
    creer_espace(client, alice, sensibilite="ecole")
    meteo.prevision_disponible = False
    etat = client.get(f"{API}/secheresse/etat", headers=alice).json()
    assert "Prévision de chaleur indisponible" in etat["avertissement"] and etat["canicule"] is None


# --- Tableau de bord ------------------------------------------------------------------------------

def test_tableau_de_bord_signale_l_episode_de_chaleur(client, db, meteo):
    alice = creer_compte(client)
    ecole = espace_avec_bilan(client, db, alice, 30.0, nom="École Jules Ferry", sensibilite="ecole")
    sans_bilan = creer_espace(client, alice, nom="EHPAD des Tilleuls", sensibilite="ehpad", latitude=45.1)
    espace_avec_bilan(client, db, alice, 30.0, nom="Square", latitude=44.5)
    tableau = client.get(f"{API}/capteurs/dashboard", headers=alice).json()
    assert tableau["canicule"] is None

    meteo.temperatures_max = {0: 34, 1: 36.5}
    tableau = client.get(f"{API}/capteurs/dashboard", headers=alice).json()
    canicule = tableau["canicule"]
    assert canicule["texte"].startswith("Épisode de chaleur prévu : 36,5 °C attendus demain (seuil 33 °C). "
                                        "2 espace(s) fréquenté(s) par un public sensible")
    assert canicule["jour"] == aujourd_hui().isoformat() and canicule["espaces_concernes"] == 3
    prioritaires = {p["espace_id"]: p for p in canicule["espaces_prioritaires"]}
    assert set(prioritaires) == {ecole["id"], sans_bilan["id"]}   # un espace sensible sans bilan est signalé aussi
    assert prioritaires[ecole["id"]]["statut_hydrique"] == "A surveiller"
    assert prioritaires[sans_bilan["id"]]["sensibilite_libelle"] == "EHPAD"
    lecture = next(c for c in tableau["capteurs"] if c["espace_id"] == ecole["id"])
    assert lecture["secheresse"]["prioritaire_canicule"] is True and lecture["secheresse"]["priorite_secheresse"] == 0


def test_tableau_de_bord_chaleur_sans_espace_sensible(client, db, meteo):
    alice = creer_compte(client)
    espace_avec_bilan(client, db, alice, 30.0)
    meteo.temperatures_max = {0: 35}
    canicule = client.get(f"{API}/capteurs/dashboard", headers=alice).json()["canicule"]
    assert canicule["espaces_prioritaires"] == []
    assert "renseignez la sensibilité" in canicule["texte"]


def test_episode_isole_entre_organisations(client, db, meteo):
    alice = creer_compte(client)
    bob = creer_compte(client, "bob@example.com")
    espace_avec_bilan(client, db, alice, 30.0, nom="École d'Alice", sensibilite="ecole")
    meteo.temperatures_max = {0: 38}
    assert client.get(f"{API}/capteurs/dashboard", headers=bob).json()["canicule"] is None
    assert client.get(f"{API}/secheresse/etat", headers=bob).json()["canicule"] is None
    assert tournee(client, bob)["canicule"] is None


# --- Simulateur de conversion : API ---------------------------------------------------------------

def simuler(client, headers, espace_id: int, couvert: str = "prairie_fauche_tardive"):
    return client.post(f"{API}/espaces-verts/{espace_id}/simulation-conversion", json={"couvert_cible": couvert},
                       headers=headers)


def ajouter_bilans(db, espace_id: int, jours: int, et0: float) -> None:
    db.add_all([BilanHydriqueJournalier(
        espace_id=espace_id, date=aujourd_hui() - timedelta(days=i), reserve_utile_fin_journee=40, indice_stress=0.1,
        statut_hydrique="Optimal", et0_mm=et0, version_modele=VERSION_MODELE) for i in range(jours)])
    db.commit()


def test_simulation_par_defaut_chiffree(client):
    alice = creer_compte(client)
    espace = creer_espace(client, alice, nom="Pelouse de la mairie", surface_m2=2000, type_irrigation="Aspersion")
    r = simuler(client, alice, espace["id"])
    assert r.status_code == 200, r.text
    corps = r.json()
    # 750 × 0,8 × 2 000 / 0,75 = 1 600 m³ ; prairie : 800 m³ ; 800 m³ × 3,50 € = 2 800 €
    assert corps["et0_annuelle"]["source"] == "defaut" and corps["et0_annuelle"]["valeur_mm"] == 750
    assert corps["et0_annuelle"]["jours_bilans"] == 0
    assert corps["actuel"] == {"kl": 0.8, "mm_par_an": 600.0, "m3_par_an": 1600.0}
    assert corps["apres_conversion"] == {"kl": 0.4, "mm_par_an": 300.0, "m3_par_an": 800.0}
    assert (corps["economie_m3_par_an"], corps["economie_eur_par_an"], corps["economie_pct"]) == (800, 2800, 50)
    assert corps["efficacite_arrosage"] == 0.75 and corps["prix_m3_par_defaut"] is True
    assert corps["couvert_cible"]["libelle"] == "Prairie, fauche tardive" and corps["fiabilite"] == "estimation"
    assert [s["couvert"]["code"] for s in corps["scenarios"]] == [
        "gazon", "prairie_fauche_tardive", "paillage_arbustif", "massif_sec"]
    assert [s["economie_m3_par_an"] for s in corps["scenarios"]] == [0, 800, 900, 1000]
    assert any("Prix du m³ par défaut" in a for a in corps["avertissements"])
    assert "WUCOLS" in corps["methode"]


def test_simulation_avec_l_et0_des_bilans_et_le_prix_de_l_organisation(client, db):
    alice = creer_compte(client)
    client.put(f"{API}/organisations/moi/impact", json={"prix_m3_eur": 4.0}, headers=alice)
    espace = creer_espace(client, alice, surface_m2=1000, type_irrigation="Goutte-à-goutte",
                          coefficient_cultural=0.6)
    ajouter_bilans(db, espace["id"], 299, 2.0)
    assert simuler(client, alice, espace["id"]).json()["et0_annuelle"]["source"] == "defaut"   # 299 jours
    db.add(BilanHydriqueJournalier(espace_id=espace["id"], date=aujourd_hui() - timedelta(days=299),
                                   reserve_utile_fin_journee=40, indice_stress=0.1, statut_hydrique="Optimal",
                                   et0_mm=2.0, version_modele=VERSION_MODELE))
    # Bilan au-delà de l'année écoulée et bilan sans ET0 (historique) : non comptés
    db.add(BilanHydriqueJournalier(espace_id=espace["id"], date=aujourd_hui() - timedelta(days=400),
                                   reserve_utile_fin_journee=40, indice_stress=0.1, statut_hydrique="Optimal",
                                   et0_mm=50.0, version_modele=VERSION_MODELE))
    db.add(BilanHydriqueJournalier(espace_id=espace["id"], date=aujourd_hui() - timedelta(days=320),
                                   reserve_utile_fin_journee=40, indice_stress=0.1, statut_hydrique="Optimal",
                                   version_modele="historique-v1"))
    db.commit()
    corps = simuler(client, alice, espace["id"], "massif_sec").json()
    assert corps["et0_annuelle"]["source"] == "bilans" and corps["et0_annuelle"]["jours_bilans"] == 300
    assert corps["et0_annuelle"]["valeur_mm"] == 730                     # 600 mm × 365 / 300
    # 730 × 0,6 × 1 000 / 0,9 = 486,7 m³ ; massif sec 0,3 : 243,3 m³ ; 243,3 × 4 € = 973 €
    assert corps["actuel"]["m3_par_an"] == pytest.approx(486.7) and corps["apres_conversion"]["m3_par_an"] == \
        pytest.approx(243.3)
    assert corps["economie_eur_par_an"] == 973 and corps["prix_m3_par_defaut"] is False
    assert corps["avertissements"] == []


def test_simulation_et0_par_defaut_de_l_organisation_et_source_d_eau(client):
    alice = creer_compte(client)
    definir_parametres(client, alice, et0_annuelle_defaut_mm=1000)
    espace = creer_espace(client, alice, surface_m2=100, source_eau="forage")
    corps = simuler(client, alice, espace["id"]).json()
    assert corps["et0_annuelle"]["valeur_mm"] == 1000 and corps["source_eau"] == "forage"
    assert corps["economie_m3_par_an"] == pytest.approx(53.3) and corps["economie_eur_par_an"] == 0
    sans_surface = creer_espace(client, alice, nom="Talus", surface_m2=None)
    corps = simuler(client, alice, sans_surface["id"]).json()
    assert corps["economie_m3_par_an"] is None and corps["economie_mm_par_an"] == 400


def test_simulation_validation(client):
    alice = creer_compte(client)
    espace = creer_espace(client, alice)
    assert simuler(client, alice, espace["id"], "bitume").status_code == 422
    r = client.post(f"{API}/espaces-verts/{espace['id']}/simulation-conversion",
                    json={"couvert_cible": "massif_sec", "kl": 0.01}, headers=alice)
    assert r.status_code == 422
    assert client.post(f"{API}/espaces-verts/{espace['id']}/simulation-conversion", json={},
                       headers=alice).status_code == 422
    assert client.get(f"{API}/espaces-verts/{espace['id']}/simulation-conversion", headers=alice).status_code == 422


def test_simulation_droits(client, db):
    alice = creer_compte(client)
    espace = creer_espace(client, alice)
    url = f"{API}/espaces-verts/{espace['id']}/simulation-conversion"
    for role, attendu in (("gestionnaire", 200), ("technicien", 403), ("lecteur", 403)):
        membre = ajouter_membre(client, db, alice, f"{role}@example.com", role)
        assert simuler(client, membre, espace["id"]).status_code == attendu, role
        r = client.get(url, params={"couvert_cible": "massif_sec"}, headers=membre)
        assert r.status_code == 200 and r.json()["couvert_cible"]["code"] == "massif_sec", role
    assert simuler(client, alice, espace["id"]).status_code == 200            # admin
    client.cookies.clear()
    assert client.get(url, params={"couvert_cible": "massif_sec"}).status_code == 401
    assert client.post(url, json={"couvert_cible": "massif_sec"}).status_code == 401


def test_simulation_isolee_entre_organisations(client):
    alice = creer_compte(client)
    bob = creer_compte(client, "bob@example.com")
    espace = creer_espace(client, alice)
    assert simuler(client, bob, espace["id"]).status_code == 404
    assert client.get(f"{API}/espaces-verts/{espace['id']}/simulation-conversion",
                      params={"couvert_cible": "gazon"}, headers=bob).status_code == 404
    assert simuler(client, alice, 999_999).status_code == 404


def test_simulation_ne_modifie_rien(client):
    alice = creer_compte(client)
    espace = creer_espace(client, alice)
    simuler(client, alice, espace["id"], "massif_sec")
    assert client.get(f"{API}/espaces-verts/{espace['id']}", headers=alice).json()["coefficient_cultural"] == 0.8


def test_contrat_openapi(client):
    chemins = client.get("/openapi.json").json()["paths"]
    assert set(chemins["/api/v1/espaces-verts/{espace_id}/simulation-conversion"]) == {"get", "post"}


# --- Migration ------------------------------------------------------------------------------------

def test_migration_sensibilite_conserve_les_donnees(monkeypatch):
    url = f"sqlite:///{os.path.join(tempfile.mkdtemp(), 'canicule.db')}"
    config = config_alembic(monkeypatch, url)
    command.upgrade(config, "0007_plantations")
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO organisations (id, nom, slug) VALUES (1, 'Ville', 'ville')"))
        conn.execute(text("INSERT INTO espaces_verts (id, nom, latitude, longitude, organisation_id, source_eau) "
                          "VALUES (10, 'Cour', 45.7, 4.8, 1, 'forage')"))

    command.upgrade(config, "head")
    with engine.begin() as conn:
        assert conn.execute(text("SELECT sensibilite, source_eau FROM espaces_verts")).one() == ("aucune", "forage")
        conn.execute(text("UPDATE espaces_verts SET sensibilite = 'creche'"))
        with pytest.raises(IntegrityError), conn.begin_nested():
            conn.execute(text("UPDATE espaces_verts SET sensibilite = 'piscine'"))

    command.downgrade(config, "0007_plantations")
    with engine.begin() as conn:
        assert conn.execute(text("SELECT nom, source_eau FROM espaces_verts")).one() == ("Cour", "forage")
        colonnes = [c[1] for c in conn.execute(text("PRAGMA table_info(espaces_verts)"))]
        assert "sensibilite" not in colonnes
    engine.dispose()


def test_tableau_de_bord_resiste_a_une_erreur_inattendue_de_prevision(client, db, meteo, monkeypatch):
    alice = creer_compte(client)
    espace_avec_bilan(client, db, alice, 30.0, sensibilite="ecole")

    def defaillante(latitude, longitude):
        raise RuntimeError("donnée inattendue")

    monkeypatch.setattr(meteo, "recuperer_prevision_journaliere", defaillante)
    r = client.get(f"{API}/capteurs/dashboard", headers=alice)
    assert r.status_code == 200 and r.json()["canicule"] is None and r.json()["capteurs"][0]["decision"] is None
