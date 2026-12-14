"""Comptabilité de l'eau et rapport d'impact : calculs chiffrés (domaine pur), période sans référence, paramètres
de l'organisation (droits, validation), GET /impact, bulletin mensuel, isolation entre organisations."""
from datetime import UTC, date, datetime, time, timedelta

import pytest

from config import settings
from domain.logic.droits import GESTIONNAIRE, LECTEUR, TECHNICIEN
from domain.logic.fao56 import VERSION_MODELE
from domain.logic.impact import (
    CALCUL,
    CHALEUR_LATENTE_MJ_KG,
    DECLARATIF,
    ESTIMATION,
    KWH_PAR_MM_M2,
    MESURE,
    PRIX_M3_DEFAUT_EUR,
    REFERENCE_MM_SEMAINE,
    REFERENCE_VOLUME_ANNUEL,
    ChiffresMois,
    DonneesEspace,
    JourBilan,
    ParametresImpact,
    ReferenceArrosage,
    SanteMois,
    besoin_theorique_mm,
    bornes_du_mois,
    calculer_impact_espace,
    chiffres_du_mois,
    doses_recommandees_mm,
    energie_rafraichissement_kwh,
    impacts_periode,
    jours_de_saison_par_an,
    jours_en_saison,
    mois_en_saison,
    mois_precedent,
    parametres_impact,
    periode_de_comparaison,
    phrases_bulletin,
    references_m3,
    synthese_impact,
    variation_pct,
)
from domain.models import ActionIrrigation, BilanHydriqueJournalier, Intervention
from tests.conftest import ajouter_membre, creer_compte, creer_espace

API = "/api/v1"
TAW, RAW = 46.5, 23.25
JUILLET = date(2026, 7, 1)
DIX_JOURS = [JUILLET + timedelta(days=i) for i in range(10)]


def jour_bilan(jour: date, et0: float = 5.0, pluie: float = 0.0, etc: float = 4.0, debut: float = 0.0,
               statut: str = "Optimal", **champs) -> JourBilan:
    return JourBilan(jour=jour, statut=statut, indice_stress=champs.pop("indice_stress", 0.0), et0_mm=et0, kl=0.8,
                     pluie_efficace_mm=pluie, etc_mm=etc, taw_mm=TAW, raw_mm=RAW, epuisement_debut_mm=debut,
                     **champs)


def donnees(espace_id: int = 1, surface: float | None = 1000, jours=None, litres: float = 15_000,
            source: str = "reseau", efficacite: float = 0.75, volumes: dict | None = None) -> DonneesEspace:
    """Espace de test ; par défaut, les litres sont versés le 3e jour (qui a un bilan FAO-56)."""
    jours = [jour_bilan(j) for j in DIX_JOURS] if jours is None else jours
    volumes = {DIX_JOURS[2]: litres} if volumes is None else volumes
    return DonneesEspace(espace_id=espace_id, nom=f"Espace {espace_id}", surface_m2=surface, efficacite=efficacite,
                         source_eau=source, jours=tuple(jours), volumes_par_jour_l=volumes, arrosages=2)


MM_25 = ParametresImpact(reference=ReferenceArrosage(REFERENCE_MM_SEMAINE, 25.0), prix_personnalise=True)


# --- Domaine pur : calculs chiffrés ---------------------------------------------------------------

def test_besoin_theorique_somme_des_parts_positives():
    # ET0 5 × KL 0,8 = 4 mm/j sans pluie ; un jour de pluie efficace de 10 mm ne crée pas de besoin négatif
    jours = [jour_bilan(j) for j in DIX_JOURS[:3]] + [jour_bilan(DIX_JOURS[3], pluie=10)]
    assert besoin_theorique_mm(jours) == pytest.approx(12.0)
    # Bilan historique (termes inconnus) : ignoré
    historique = JourBilan(jour=DIX_JOURS[4], statut="Optimal", indice_stress=0.2)
    assert not historique.fao56
    assert besoin_theorique_mm([*jours, historique]) == pytest.approx(12.0)


def test_doses_recommandees_remise_a_la_capacite_au_champ_au_dela_de_la_rfu():
    # 4 mm/j depuis une réserve pleine : 24 mm au 6e jour (> RFU 23,25) → dose de 24 mm, puis 16 mm sans dose
    assert doses_recommandees_mm([jour_bilan(j) for j in DIX_JOURS]) == pytest.approx(24.0)
    # La pluie remplit la réserve : aucune dose
    pluvieux = [jour_bilan(j, pluie=5) for j in DIX_JOURS]
    assert doses_recommandees_mm(pluvieux) == 0
    # Départ déjà épuisé (20 mm) : dose dès le premier jour (24 mm)
    assert doses_recommandees_mm([jour_bilan(DIX_JOURS[0], debut=20)]) == pytest.approx(24.0)
    assert doses_recommandees_mm([]) == 0


def test_energie_de_rafraichissement():
    assert KWH_PAR_MM_M2 == round(CHALEUR_LATENTE_MJ_KG / 3.6, 2)
    assert energie_rafraichissement_kwh(40.0, 1000) == pytest.approx(27_200)
    assert energie_rafraichissement_kwh(40.0, None) is None


def test_saison():
    assert mois_en_saison(4, 4, 10) and mois_en_saison(10, 4, 10) and not mois_en_saison(11, 4, 10)
    # Saison à cheval sur deux années
    assert mois_en_saison(1, 11, 2) and mois_en_saison(11, 11, 2) and not mois_en_saison(5, 11, 2)
    assert jours_de_saison_par_an(4, 10) == 214
    assert jours_en_saison(date(2026, 3, 25), date(2026, 4, 5), 4, 10) == 5
    assert jours_en_saison(date(2026, 1, 1), date(2026, 12, 31), 4, 10) == 214
    assert jours_en_saison(date(2026, 11, 1), date(2026, 11, 30), 4, 10) == 0


def test_impact_d_un_espace_avec_reference_en_mm_par_semaine():
    espace = donnees()
    references = references_m3([espace], MM_25, DIX_JOURS[0], DIX_JOURS[-1])
    # 25 mm/semaine × 10 jours de saison ÷ 7 × 1 000 m² = 35,714 m³
    assert references[1] == pytest.approx(35.714, abs=1e-3)
    impact = calculer_impact_espace(espace, references[1], MM_25)
    assert impact.besoin_mm == pytest.approx(40.0)
    assert impact.besoin_m3 == pytest.approx(40.0)
    assert impact.recommande_m3 == pytest.approx(24.0 / 0.75)
    assert impact.reel_m3 == pytest.approx(15.0)
    assert impact.economies_m3 == pytest.approx(20.714, abs=1e-3)
    assert impact.economies_eur == pytest.approx(20.714 * 3.5, abs=1e-2)
    assert impact.taux_couverture_pct == pytest.approx(37.5)
    assert impact.energie_kwh == pytest.approx(27_200)
    assert impact.jours_avec_bilan == 10 and impact.dernier_statut == "Optimal"
    assert impact.co2_kg > 0


def test_eau_hors_reseau_non_valorisee_en_euros():
    impact = calculer_impact_espace(donnees(source="forage"), 35.0, MM_25)
    assert impact.economies_m3 == pytest.approx(20.0) and impact.economies_eur == 0


def test_reference_volume_annuel_repartie_par_saison_et_surface():
    parametres = ParametresImpact(reference=ReferenceArrosage(REFERENCE_VOLUME_ANNUEL, 1000.0))
    espaces = [donnees(1, 1000), donnees(2, 3000), donnees(3, None)]
    references = references_m3(espaces, parametres, DIX_JOURS[0], DIX_JOURS[-1])
    total = 1000 * 10 / 214
    assert references[1] == pytest.approx(total / 4) and references[2] == pytest.approx(total * 3 / 4)
    assert references[3] is None


def test_sans_reference_estimation_par_le_besoin():
    espace = donnees()
    parametres = ParametresImpact()
    references = references_m3([espace], parametres, DIX_JOURS[0], DIX_JOURS[-1])
    assert references[1] == pytest.approx(40.0 / 0.75)
    synthese = synthese_impact([calculer_impact_espace(espace, references[1], parametres)], parametres)
    assert synthese.reference_estimee is True
    assert synthese.volume_reference.fiabilite == ESTIMATION
    assert synthese.economies_m3.fiabilite == ESTIMATION and synthese.economies_eur.fiabilite == ESTIMATION
    assert synthese.economies_m3.valeur == pytest.approx(40.0 / 0.75 - 15)
    assert "non renseignée" in synthese.volume_reference.methode
    assert any("estimation" in a for a in synthese.avertissements)
    assert "valeur par défaut" in synthese.economies_eur.methode


def test_synthese_chiffres_methodes_et_fiabilites():
    espaces = [donnees(1), donnees(2, surface=None, litres=2000)]
    synthese = synthese_impact(impacts_periode(espaces, MM_25, DIX_JOURS[0], DIX_JOURS[-1]), MM_25)
    assert synthese.besoin_theorique.valeur == pytest.approx(40.0) and synthese.besoin_theorique.fiabilite == CALCUL
    # Le volume réel compte tous les espaces ; la couverture, ceux dont la surface est connue
    assert synthese.volume_reel.valeur == pytest.approx(17.0) and synthese.volume_reel.fiabilite == MESURE
    assert synthese.taux_couverture.valeur == pytest.approx(37.5)
    assert synthese.volume_reference.fiabilite == DECLARATIF
    assert "25 mm par semaine" in synthese.volume_reference.methode
    assert synthese.economies_m3.fiabilite == CALCUL
    # Référence et économies : espaces de surface connue ; le réel comparé est sur le même périmètre
    assert synthese.volume_reel_compare.valeur == pytest.approx(15.0)
    assert synthese.volume_reference.valeur - synthese.volume_reel_compare.valeur == pytest.approx(
        synthese.economies_m3.valeur)
    assert "surface connue" in synthese.economies_m3.methode
    assert any("Économies calculées sur 1 espace(s) sur 2 : 2 m³ versés" in a for a in synthese.avertissements)
    climat = synthese.correction_climat
    assert climat.rapport_reel_besoin == pytest.approx(0.375)
    assert climat.rapport_reference_besoin == pytest.approx(35.714 / 40, abs=1e-4)
    # Le besoin s'annule : économie relative = 1 − réel comparé ÷ référence ; climat non neutralisé
    assert climat.economie_pct == pytest.approx((1 - 15 / 35.714) * 100, abs=0.01)
    assert climat.climat_neutralise is False and "calendrier fixe" in climat.methode
    assert synthese.energie_rafraichissement.fiabilite == ESTIMATION
    assert synthese.carbone.fiabilite == ESTIMATION and "Nowak" in synthese.carbone.methode
    assert any("Surface inconnue pour 1 espace" in a for a in synthese.avertissements)
    for chiffre in (synthese.besoin_theorique, synthese.volume_recommande, synthese.economies_eur):
        assert chiffre.methode


def test_parametres_lus_avec_defauts_champ_par_champ():
    assert parametres_impact(None) == ParametresImpact()
    lus = parametres_impact({"impact": {"prix_m3_eur": 4.2, "reference_arrosage": {"type": "mm_semaine", "valeur": 20},
                                        "saison": {"mois_debut": 5, "mois_fin": 9}}})
    assert lus.prix_m3_eur == 4.2 and lus.prix_personnalise
    assert lus.reference == ReferenceArrosage(REFERENCE_MM_SEMAINE, 20.0)
    assert (lus.mois_debut_saison, lus.mois_fin_saison) == (5, 9)
    # Valeurs illisibles : défauts, jamais une référence inventée
    illisibles = parametres_impact({"impact": {"prix_m3_eur": "cher", "reference_arrosage": {"type": "autre"},
                                               "saison": {"mois_debut": 13}}})
    assert illisibles.prix_m3_eur == PRIX_M3_DEFAUT_EUR and not illisibles.prix_personnalise
    assert illisibles.reference is None and illisibles.mois_debut_saison == 4
    assert parametres_impact({"impact": {"reference_arrosage": {"type": "mm_semaine", "valeur": -3}}}).reference is None


def test_bulletin_bornes_variation_et_phrases():
    assert bornes_du_mois(JUILLET, date(2026, 10, 7)) == (JUILLET, date(2026, 7, 31), False)
    assert bornes_du_mois(date(2026, 10, 1), date(2026, 10, 7)) == (date(2026, 10, 1), date(2026, 10, 7), True)
    assert mois_precedent(date(2026, 1, 1)) == date(2025, 12, 1)
    assert variation_pct(80, 100) == pytest.approx(-20) and variation_pct(5, 0) is None
    actuel = ChiffresMois(JUILLET, 80.0, 20.0, 70.0, SanteMois(9, 10), espaces=10)
    avant = ChiffresMois(date(2026, 6, 1), 100.0, 5.0, 17.5, SanteMois(8, 10), espaces=10, au=date(2026, 6, 30))
    phrases = phrases_bulletin(actuel, avant, ParametresImpact(), None)
    assert phrases[0] == ("En juillet 2026, 80 m³ d'eau ont été versés sur les espaces verts, soit 20 % de moins "
                          "qu'en juin 2026.")
    assert phrases[1] == ("Par rapport à la pratique d'arrosage de référence, 20 m³ ont été économisés, soit environ "
                          "70 € (au prix indicatif de 3,50 €/m³).")
    assert "estimation" in phrases[2]
    assert phrases[3] == "9 espace(s) sur 10 suivi(s) sont en bonne santé hydrique en fin de mois (90 %)."
    # Surconsommation, aucun arrosage, mois en cours
    trop = ChiffresMois(JUILLET, 0.0, -12.0, -42.0, SanteMois(0, 0), espaces=3)
    phrases = phrases_bulletin(trop, avant, MM_25, date(2026, 7, 7))
    assert phrases[0] == "En juillet 2026, aucun arrosage n'a été enregistré."
    assert phrases[1] == "L'arrosage a dépassé la pratique de référence de 12 m³."
    assert phrases[2] == "Aucun espace n'a de bilan hydrique ce mois-ci."
    assert phrases[3] == "Mois en cours : chiffres arrêtés au 7 juillet 2026, comparés aux mêmes jours de juin 2026."


# --- API -----------------------------------------------------------------------------------------

def ajouter_bilans(db, espace_id: int, jours: list[date], statut: str = "Optimal", **champs) -> None:
    for jour in jours:
        db.add(BilanHydriqueJournalier(
            espace_id=espace_id, date=jour, reserve_utile_fin_journee=TAW, indice_stress=0.0, statut_hydrique=statut,
            epuisement_debut_mm=0, epuisement_fin_mm=4, et0_mm=champs.get("et0", 5), kl=0.8, ks=1, etc_mm=4,
            pluie_mm=0, pluie_efficace_mm=0, arrosage_mm=0, drainage_mm=0, taw_mm=TAW, raw_mm=RAW,
            version_modele=VERSION_MODELE))
    db.commit()


def ajouter_arrosage(db, espace_id: int, jour: date, litres: float, surface: float = 1000,
                     avec_intervention: bool = True) -> None:
    quand = datetime.combine(jour, time(12), tzinfo=UTC)
    intervention_id = None
    if avec_intervention:
        intervention = Intervention(espace_id=espace_id, type="arrosage", statut="terminee", volume_eau_l=litres,
                                    realisee_le=quand)
        db.add(intervention)
        db.flush()
        intervention_id = intervention.id
    db.add(ActionIrrigation(espace_id=espace_id, quantite_mm=litres / surface, timestamp=quand,
                            intervention_id=intervention_id))
    db.commit()


def parc_de_juillet(client, db, headers, **champs) -> dict:
    """1 000 m² en aspersion : 10 jours à 4 mm/j de besoin, 15 m³ versés en deux arrosages."""
    espace = creer_espace(client, headers, type_irrigation="aspersion", **champs)
    ajouter_bilans(db, espace["id"], DIX_JOURS)
    ajouter_arrosage(db, espace["id"], DIX_JOURS[2], 10_000)
    ajouter_arrosage(db, espace["id"], DIX_JOURS[6], 5_000, avec_intervention=False)
    return espace


def definir_reference(client, headers, **parametres):
    r = client.put(f"{API}/organisations/moi/impact", headers=headers, json=parametres)
    assert r.status_code == 200, r.text
    return r.json()


def test_parametres_impact_lecture_par_defaut_et_modification(client, db):
    alice = creer_compte(client)
    lu = client.get(f"{API}/organisations/moi/impact", headers=alice).json()
    assert lu["prix_m3_eur"] == 3.5 and lu["reference_arrosage"] is None and lu["personnalises"] is False
    assert lu["saison"] == {"mois_debut": 4, "mois_fin": 10} and "ordre de grandeur" in lu["note_prix"]

    lu = definir_reference(client, alice, prix_m3_eur=4.1, reference_arrosage={"type": "mm_semaine", "valeur": 25})
    assert lu["prix_m3_eur"] == 4.1 and lu["reference_arrosage"] == {"type": "mm_semaine", "valeur": 25.0}
    assert lu["personnalises"] is True
    # Les autres paramètres de l'organisation ne les effacent pas (route dédiée)
    r = client.put(f"{API}/organisations/moi", headers=alice, json={"parametres": {"capacite_citerne_l": 2000,
                                                                                   "impact": {"prix_m3_eur": 1}}})
    assert r.status_code == 200
    assert r.json()["parametres"]["impact"]["prix_m3_eur"] == 4.1
    assert r.json()["parametres"]["capacite_citerne_l"] == 2000
    # Remplacement complet : un champ omis reprend son défaut
    lu = definir_reference(client, alice, saison={"mois_debut": 5, "mois_fin": 9})
    assert lu["prix_m3_eur"] == 3.5 and lu["reference_arrosage"] is None and lu["saison"]["mois_debut"] == 5


@pytest.mark.parametrize("corps", [
    {"prix_m3_eur": 0},
    {"prix_m3_eur": 51},
    {"reference_arrosage": {"type": "mm_semaine", "valeur": 250}},
    {"reference_arrosage": {"type": "litres", "valeur": 3}},
    {"reference_arrosage": {"type": "volume_annuel_m3", "valeur": 0}},
    {"saison": {"mois_debut": 0, "mois_fin": 10}},
    {"inconnu": 1},
])
def test_parametres_impact_invalides(client, corps):
    alice = creer_compte(client)
    assert client.put(f"{API}/organisations/moi/impact", headers=alice, json=corps).status_code == 422


@pytest.mark.parametrize("role, attendu", [(GESTIONNAIRE, 200), (TECHNICIEN, 403), (LECTEUR, 403)])
def test_parametres_impact_reserves_au_gestionnaire(client, db, role, attendu):
    alice = creer_compte(client)
    membre = ajouter_membre(client, db, alice, f"{role}@example.com", role)
    r = client.put(f"{API}/organisations/moi/impact", headers=membre, json={"prix_m3_eur": 3})
    assert r.status_code == attendu
    assert client.get(f"{API}/organisations/moi/impact", headers=membre).status_code == 200


def test_rapport_impact_chiffre_avec_reference(client, db):
    alice = creer_compte(client)
    espace = parc_de_juillet(client, db, alice)
    definir_reference(client, alice, reference_arrosage={"type": "mm_semaine", "valeur": 25})
    r = client.get(f"{API}/impact/", headers=alice, params={"du": "2026-07-01", "au": "2026-07-10"})
    assert r.status_code == 200, r.text
    rapport = r.json()
    assert rapport["jours"] == 10 and rapport["jours_en_saison"] == 10 and rapport["reference_estimee"] is False
    synthese = rapport["synthese"]
    assert synthese["besoin_theorique"] == {"valeur": 40.0, "unite": "m³", "methode": synthese["besoin_theorique"]
                                            ["methode"], "fiabilite": "calcul"}
    assert synthese["volume_recommande"]["valeur"] == 32.0
    # Arrosage sans intervention d'origine : hauteur comptée × surface (5 mm × 1 000 m²)
    assert synthese["volume_reel"]["valeur"] == 15.0 and synthese["volume_reel"]["fiabilite"] == "mesure"
    assert synthese["volume_reference"]["valeur"] == 35.7
    assert synthese["economies_m3"]["valeur"] == 20.7 and synthese["economies_m3"]["fiabilite"] == "calcul"
    assert synthese["economies_eur"]["valeur"] == 72 and synthese["economies_eur"]["fiabilite"] == "estimation"
    assert synthese["taux_couverture"]["valeur"] == 37.5
    assert synthese["correction_climat"]["economie_pct"] == 58.0
    assert synthese["energie_rafraichissement"]["valeur"] == 27_200
    assert synthese["carbone"]["unite"] == "kg CO2" and synthese["carbone"]["valeur"] > 0
    detail = rapport["espaces"]
    assert [d["espace_id"] for d in detail] == [espace["id"]]
    assert detail[0]["arrosages"] == 2 and detail[0]["besoin_mm"] == 40.0 and detail[0]["volume_reel_m3"] == 15.0
    assert rapport["avertissements"] == []


def test_rapport_impact_periode_sans_reference(client, db):
    alice = creer_compte(client)
    parc_de_juillet(client, db, alice)
    rapport = client.get(f"{API}/impact/", headers=alice, params={"du": "2026-07-01", "au": "2026-07-31"}).json()
    assert rapport["reference_estimee"] is True
    synthese = rapport["synthese"]
    assert synthese["volume_reference"]["fiabilite"] == "estimation"
    assert synthese["volume_reference"]["valeur"] == pytest.approx(53.3)
    assert synthese["economies_m3"]["fiabilite"] == "estimation"
    assert synthese["correction_climat"]["climat_neutralise"] is True
    assert any("estimation" in a for a in rapport["avertissements"])
    assert any("une partie de la période seulement pour 1 espace(s)" in a and "sous-estimées" in a
               for a in rapport["avertissements"])


def test_rapport_impact_periode_sans_donnees(client):
    alice = creer_compte(client)
    creer_espace(client, alice)
    rapport = client.get(f"{API}/impact/", headers=alice, params={"du": "2026-01-01", "au": "2026-01-31"}).json()
    synthese = rapport["synthese"]
    # Aucun bilan FAO-56 : besoin inconnu (null), jamais compté nul
    assert synthese["volume_reel"]["valeur"] == 0 and synthese["besoin_theorique"]["valeur"] is None
    assert synthese["taux_couverture"]["valeur"] is None
    assert rapport["espaces"][0]["besoin_mm"] is None and rapport["espaces"][0]["besoin_m3"] is None
    assert any("Aucun bilan FAO-56" in a for a in rapport["avertissements"])


def test_rapport_impact_compte_un_arrosage_saisi_par_l_api(client):
    alice = creer_compte(client)
    espace = creer_espace(client, alice)
    r = client.post(f"{API}/interventions/", headers=alice, json={
        "espace_id": espace["id"], "type": "arrosage", "statut": "terminee", "volume_eau_l": 2500})
    assert r.status_code == 201, r.text
    rapport = client.get(f"{API}/impact/", headers=alice).json()
    assert rapport["synthese"]["volume_reel"]["valeur"] == 2.5
    assert rapport["au"] == datetime.now(settings.fuseau).date().isoformat()


def test_rapport_impact_dates(client):
    alice = creer_compte(client)
    aujourd_hui = datetime.now(settings.fuseau).date()
    assert client.get(f"{API}/impact/", headers=alice,
                      params={"du": "2026-07-10", "au": "2026-07-01"}).status_code == 422
    assert client.get(f"{API}/impact/", headers=alice,
                      params={"du": "2020-01-01", "au": "2024-01-01"}).status_code == 422
    assert client.get(f"{API}/impact/", headers=alice, params={"du": "1999-12-31"}).status_code == 422
    # Fin dans le futur : ramenée à aujourd'hui ; début dans le futur : refusé
    futur = (aujourd_hui + timedelta(days=40)).isoformat()
    r = client.get(f"{API}/impact/", headers=alice, params={"au": futur})
    assert r.status_code == 200 and r.json()["au"] == aujourd_hui.isoformat()
    assert r.json()["du"] == aujourd_hui.replace(month=1, day=1).isoformat()
    assert client.get(f"{API}/impact/", headers=alice, params={"du": futur}).status_code == 422


@pytest.mark.parametrize("role", [LECTEUR, TECHNICIEN, GESTIONNAIRE])
def test_impact_et_bulletin_lisibles_par_tout_membre(client, db, role):
    alice = creer_compte(client)
    membre = ajouter_membre(client, db, alice, f"{role}@example.com", role)
    assert client.get(f"{API}/impact/", headers=membre).status_code == 200
    assert client.get(f"{API}/impact/bulletin", headers=membre, params={"mois": "2026-07"}).status_code == 200
    assert client.get(f"{API}/organisations/moi/impact", headers=membre).status_code == 200


def test_impact_exige_une_connexion(client):
    assert client.get(f"{API}/impact/").status_code == 401
    assert client.get(f"{API}/impact/bulletin").status_code == 401


def test_isolation_entre_organisations(client, db):
    alice = creer_compte(client)
    bob = creer_compte(client, "bob@example.com")
    parc_de_juillet(client, db, bob, nom="Parc de Bob")
    espace_alice = creer_espace(client, alice, nom="Square d'Alice")
    params = {"du": "2026-07-01", "au": "2026-07-31"}
    rapport = client.get(f"{API}/impact/", headers=alice, params=params).json()
    assert [e["nom"] for e in rapport["espaces"]] == ["Square d'Alice"]
    assert rapport["espaces"][0]["espace_id"] == espace_alice["id"]
    assert rapport["synthese"]["volume_reel"]["valeur"] == 0
    assert rapport["synthese"]["besoin_theorique"]["valeur"] is None
    bulletin = client.get(f"{API}/impact/bulletin", headers=alice, params={"mois": "2026-07"}).json()
    assert bulletin["eau_consommee"]["valeur"] == 0 and bulletin["espaces_bonne_sante"]["espaces_suivis"] == 0
    # Les paramètres d'une organisation ne s'appliquent pas à l'autre
    definir_reference(client, bob, prix_m3_eur=9)
    assert client.get(f"{API}/organisations/moi/impact", headers=alice).json()["prix_m3_eur"] == 3.5
    rapport_bob = client.get(f"{API}/impact/", headers=bob, params=params).json()
    assert rapport_bob["synthese"]["volume_reel"]["valeur"] == 15.0


def test_bulletin_mensuel_compare_au_mois_precedent(client, db):
    alice = creer_compte(client)
    espace = parc_de_juillet(client, db, alice)
    second = creer_espace(client, alice, nom="Square", latitude=45.0)
    ajouter_bilans(db, second["id"], DIX_JOURS, statut="Critique")
    # Juin : 20 m³ versés
    ajouter_bilans(db, espace["id"], [date(2026, 6, 10)])
    ajouter_arrosage(db, espace["id"], date(2026, 6, 10), 20_000)
    definir_reference(client, alice, prix_m3_eur=4, reference_arrosage={"type": "mm_semaine", "valeur": 25})

    r = client.get(f"{API}/impact/bulletin", headers=alice, params={"mois": "2026-07"})
    assert r.status_code == 200, r.text
    bulletin = r.json()
    assert bulletin["mois"] == "2026-07" and bulletin["libelle"] == "juillet 2026"
    assert bulletin["du"] == "2026-07-01" and bulletin["au"] == "2026-07-31" and bulletin["mois_en_cours"] is False
    assert bulletin["mois_precedent"] == "2026-06" and bulletin["reference_estimee"] is False
    eau = bulletin["eau_consommee"]
    assert eau["valeur"] == 15.0 and eau["mois_precedent"] == 20.0 and eau["variation_pct"] == -25.0
    assert eau["fiabilite"] == "mesure" and eau["methode"]
    # Juillet entier : 25 mm/semaine × 31 jours ÷ 7 sur 1 000 m² (110,7 m³) + le square (sans arrosage)
    reference_juillet = 25 * 31 / 7
    economie = bulletin["eau_economisee"]
    assert economie["valeur"] == pytest.approx(reference_juillet * 2 - 15, abs=0.1)
    assert bulletin["euros_economises"]["valeur"] == pytest.approx((reference_juillet * 2 - 15) * 4, abs=1)
    assert bulletin["euros_economises"]["fiabilite"] == "calcul"
    sante = bulletin["espaces_bonne_sante"]
    assert sante["valeur"] == 1 and sante["espaces_suivis"] == 2 and sante["pourcentage"] == 50.0
    assert sante["mois_precedent"] == 1
    phrases = bulletin["phrases"]
    assert phrases[0].startswith("En juillet 2026, 15 m³ d'eau ont été versés") and "25 % de moins" in phrases[0]
    assert "m³ ont été économisés, soit environ" in phrases[1]
    assert phrases[2] == "1 espace(s) sur 2 suivi(s) sont en bonne santé hydrique en fin de mois (50 %)."
    assert len(phrases) == 3


def test_bulletin_mois_par_defaut_en_cours_et_futur(client):
    alice = creer_compte(client)
    aujourd_hui = datetime.now(settings.fuseau).date()
    r = client.get(f"{API}/impact/bulletin", headers=alice)
    assert r.status_code == 200 and r.json()["mois"] == f"{mois_precedent(aujourd_hui):%Y-%m}"
    assert r.json()["reference_estimee"] is True
    en_cours = client.get(f"{API}/impact/bulletin", headers=alice, params={"mois": f"{aujourd_hui:%Y-%m}"}).json()
    assert en_cours["mois_en_cours"] is True and en_cours["au"] == aujourd_hui.isoformat()
    assert en_cours["phrases"][-1].startswith("Mois en cours : chiffres arrêtés au")
    suivant = (aujourd_hui.replace(day=1) + timedelta(days=32)).replace(day=1)
    assert client.get(f"{API}/impact/bulletin", headers=alice,
                      params={"mois": f"{suivant:%Y-%m}"}).status_code == 422
    for invalide in ("2026-13", "2026-7", "juillet", "1999-12", "0000-01", "2101-01"):
        assert client.get(f"{API}/impact/bulletin", headers=alice, params={"mois": invalide}).status_code == 422


# --- Corrections de relecture ---------------------------------------------------------------------

def historique(jour: date) -> JourBilan:
    """Bilan antérieur au moteur FAO-56 (historique-v1) : termes inconnus."""
    return JourBilan(jour=jour, statut="Optimal", indice_stress=0.1)


def test_reference_estimee_non_calculable_sans_bilan_fao56():
    # 1 000 m², pas de référence, uniquement des bilans historiques, 15 m³ versés : pas de « surconsommation »
    parametres = ParametresImpact()
    espace = donnees(jours=[historique(j) for j in DIX_JOURS])
    references = references_m3([espace], parametres, DIX_JOURS[0], DIX_JOURS[-1])
    assert references[1] is None
    impact = calculer_impact_espace(espace, references[1], parametres)
    assert impact.reference_m3 is None and impact.economies_m3 is None and impact.economies_eur is None
    synthese = synthese_impact([impact], parametres, 10)
    assert synthese.economies_m3.valeur is None and synthese.economies_eur.valeur is None
    assert synthese.volume_reel_compare.valeur is None and synthese.correction_climat.economie_pct is None
    assert synthese.volume_reel.valeur == pytest.approx(15.0)
    assert any("économies ne sont pas calculables" in a for a in synthese.avertissements)
    # Bulletin : message clair, aucune phrase « a dépassé la pratique de référence »
    mois = chiffres_du_mois(JUILLET, DIX_JOURS[-1], [impact], parametres, 10)
    assert mois.eau_economisee_m3 is None and mois.exclus_bilan == 1
    avant = chiffres_du_mois(date(2026, 6, 1), date(2026, 6, 30), [], parametres, 30)
    phrases = phrases_bulletin(mois, avant, parametres, None)
    assert phrases[1] == ("Économies non calculables : la pratique d'arrosage d'avant GreenGuard n'est pas renseignée "
                          "et aucun espace n'a de bilan hydrique calculé sur la période pour l'estimer.")
    assert not any("dépassé" in p for p in phrases)
    # Avec une référence déclarée, la référence ne dépend pas des bilans : économies calculées
    references = references_m3([espace], MM_25, DIX_JOURS[0], DIX_JOURS[-1])
    assert calculer_impact_espace(espace, references[1], MM_25).economies_m3 == pytest.approx(20.714, abs=1e-3)


def test_reference_estimee_couverture_partielle_signalee():
    parametres = ParametresImpact()
    complet, partiel = donnees(1), donnees(2, jours=[jour_bilan(j) for j in DIX_JOURS[:4]])
    references = references_m3([complet, partiel], parametres, DIX_JOURS[0], DIX_JOURS[-1])
    impacts = [calculer_impact_espace(e, references[e.espace_id], parametres) for e in (complet, partiel)]
    synthese = synthese_impact(impacts, parametres, 10)
    assert [a for a in synthese.avertissements if "une partie de la période" in a] == [
        "Bilans FAO-56 sur une partie de la période seulement pour 1 espace(s) (Espace 2) : le taux de couverture et "
        "les rapports au besoin ne comptent que les jours ayant un bilan ; la référence estimée ne couvre aussi que "
        "ces jours, le volume réel toute la période : leurs économies sont sous-estimées."]
    mois = chiffres_du_mois(JUILLET, DIX_JOURS[-1], impacts, parametres, 10)
    assert mois.couverture_partielle == 1
    phrases = phrases_bulletin(mois, mois, parametres, None)
    assert any(p.startswith("Estimation partielle : 1 espace(s)") for p in phrases)
    # Avec une référence déclarée, la couverture partielle reste signalée (rapports au besoin), mais pas comme une
    # sous-estimation des économies : la référence déclarée couvre toute la période
    impacts = [calculer_impact_espace(e, 30.0, MM_25) for e in (complet, partiel)]
    partiels = [a for a in synthese_impact(impacts, MM_25, 10).avertissements if "une partie de la période" in a]
    assert len(partiels) == 1 and "rapports au besoin" in partiels[0] and "sous-estimées" not in partiels[0]
    assert chiffres_du_mois(JUILLET, DIX_JOURS[-1], impacts, MM_25, 10).couverture_partielle == 0


def test_methode_climat_selon_le_type_de_reference():
    espace = donnees()
    estimee = ParametresImpact()
    annuel = ParametresImpact(reference=ReferenceArrosage(REFERENCE_VOLUME_ANNUEL, 1000.0))
    for parametres, neutralise, extrait in ((estimee, True, "le climat est neutralisé"),
                                            (MM_25, False, "calendrier fixe"),
                                            (annuel, False, "aucune correction climatique")):
        references = references_m3([espace], parametres, DIX_JOURS[0], DIX_JOURS[-1])
        synthese = synthese_impact([calculer_impact_espace(espace, references[1], parametres)], parametres, 10)
        climat = synthese.correction_climat
        assert climat.climat_neutralise is neutralise and extrait in climat.methode
        # Toujours : économie relative = économies ÷ référence
        assert climat.economie_pct == pytest.approx(
            synthese.economies_m3.valeur / synthese.volume_reference.valeur * 100)
    # Référence estimée : 1 − efficacité × réel ÷ besoin
    references = references_m3([espace], estimee, DIX_JOURS[0], DIX_JOURS[-1])
    synthese = synthese_impact([calculer_impact_espace(espace, references[1], estimee)], estimee, 10)
    assert synthese.correction_climat.economie_pct == pytest.approx((1 - 0.75 * 15 / 40) * 100)


def test_reference_volume_annuel_compare_tout_le_reel():
    # Le volume annuel couvre tout le patrimoine : l'eau versée sur un espace sans surface est retranchée aussi
    parametres = ParametresImpact(reference=ReferenceArrosage(REFERENCE_VOLUME_ANNUEL, 1000.0), prix_m3_eur=2.0,
                                  prix_personnalise=True)
    espaces = [donnees(1, 1000, litres=10_000), donnees(2, None, litres=3_000),
               donnees(3, None, litres=1_000, source="forage")]
    references = references_m3(espaces, parametres, DIX_JOURS[0], DIX_JOURS[-1])
    impacts = [calculer_impact_espace(e, references[e.espace_id], parametres) for e in espaces]
    synthese = synthese_impact(impacts, parametres, 10)
    total = 1000 * 10 / 214
    assert synthese.volume_reference.valeur == pytest.approx(total)
    assert synthese.volume_reel_compare.valeur == pytest.approx(14.0) == synthese.volume_reel.valeur
    assert synthese.economies_m3.valeur == pytest.approx(total - 14.0)
    # Euros : eau du réseau seulement (le forage de l'espace 3 n'est pas valorisé)
    assert synthese.economies_eur.valeur == pytest.approx((total - 10.0) * 2 - 3.0 * 2)
    assert "tout le volume réel est comparé" in synthese.economies_m3.methode
    assert not any("Économies calculées sur" in a for a in synthese.avertissements)


def test_bulletin_sans_aucun_espace_et_surfaces_inconnues():
    parametres = ParametresImpact()
    vide = chiffres_du_mois(JUILLET, date(2026, 7, 31), [], parametres, 31)
    phrases = phrases_bulletin(vide, vide, parametres, None)
    assert phrases[1] == "Aucun espace vert n'est enregistré : il n'y a pas d'économies à calculer."
    assert not any("estimation" in p for p in phrases)
    sans_surface = calculer_impact_espace(donnees(surface=None), None, MM_25)
    mois = chiffres_du_mois(JUILLET, date(2026, 7, 31), [sans_surface], MM_25, 31)
    assert phrases_bulletin(mois, vide, MM_25, None)[1] == (
        "Économies non calculables : la surface des espaces n'est pas renseignée.")
    # Calcul partiel : périmètre annoncé
    avec_surface = calculer_impact_espace(donnees(2), 30.0, MM_25)
    mois = chiffres_du_mois(JUILLET, date(2026, 7, 31), [sans_surface, avec_surface], MM_25, 31)
    assert "Calcul limité à 1 espace(s) sur 2 : surface manquant pour les autres." in phrases_bulletin(
        mois, vide, MM_25, None)


def test_mois_en_cours_compare_aux_memes_jours_du_mois_precedent():
    assert periode_de_comparaison(date(2026, 10, 1), date(2026, 10, 7), True) == (date(2026, 9, 1),
                                                                                  date(2026, 9, 7))
    assert periode_de_comparaison(date(2026, 7, 1), date(2026, 7, 31), False) == (date(2026, 6, 1),
                                                                                  date(2026, 6, 30))
    # Quantième absent du mois précédent : borné à sa fin
    assert periode_de_comparaison(date(2026, 3, 1), date(2026, 3, 30), True) == (date(2026, 2, 1),
                                                                                 date(2026, 2, 28))
    actuel = ChiffresMois(date(2026, 10, 1), 8.0, None, None, SanteMois(1, 2), espaces=2)
    avant = ChiffresMois(date(2026, 9, 1), 10.0, None, None, SanteMois(1, 2), espaces=2, au=date(2026, 9, 7))
    phrases = phrases_bulletin(actuel, avant, MM_25, date(2026, 10, 7))
    assert phrases[0] == ("En octobre 2026, 8 m³ d'eau ont été versés sur les espaces verts, soit 20 % de moins que "
                          "sur la période du 1er au 7 septembre 2026.")
    assert "à ce jour" in phrases[-2] and "fin de mois" not in phrases[-2]
    assert phrases[-1] == ("Mois en cours : chiffres arrêtés au 7 octobre 2026, comparés aux mêmes jours de "
                           "septembre 2026.")


def test_bulletin_du_mois_en_cours_par_l_api(client, db):
    alice = creer_compte(client)
    aujourd_hui = datetime.now(settings.fuseau).date()
    espace = creer_espace(client, alice)
    debut_avant, fin_avant = periode_de_comparaison(aujourd_hui.replace(day=1), aujourd_hui, True)
    # Mois précédent : 4 m³ dans la période comparable, 30 m³ après (hors comparaison)
    ajouter_arrosage(db, espace["id"], fin_avant, 4_000)
    if fin_avant.day < 28:
        ajouter_arrosage(db, espace["id"], fin_avant + timedelta(days=1), 30_000)
    r = client.get(f"{API}/impact/bulletin", headers=alice, params={"mois": f"{aujourd_hui:%Y-%m}"})
    assert r.status_code == 200, r.text
    bulletin = r.json()
    assert bulletin["precedent_du"] == debut_avant.isoformat() and bulletin["precedent_au"] == fin_avant.isoformat()
    assert bulletin["eau_consommee"]["mois_precedent"] == 4.0
    # Mois complet : le mois précédent entier
    passe = client.get(f"{API}/impact/bulletin", headers=alice, params={"mois": "2026-07"}).json()
    assert (passe["precedent_du"], passe["precedent_au"]) == ("2026-06-01", "2026-06-30")


def test_rapport_et_bulletin_sans_bilan_fao56_par_l_api(client, db):
    alice = creer_compte(client)
    espace = creer_espace(client, alice)
    ajouter_arrosage(db, espace["id"], DIX_JOURS[2], 15_000)
    rapport = client.get(f"{API}/impact/", headers=alice, params={"du": "2026-07-01", "au": "2026-07-31"}).json()
    synthese = rapport["synthese"]
    assert synthese["volume_reel"]["valeur"] == 15.0
    assert synthese["economies_m3"]["valeur"] is None and synthese["economies_eur"]["valeur"] is None
    assert rapport["espaces"][0]["volume_reference_m3"] is None and rapport["espaces"][0]["economies_m3"] is None
    bulletin = client.get(f"{API}/impact/bulletin", headers=alice, params={"mois": "2026-07"}).json()
    assert bulletin["eau_economisee"]["valeur"] is None
    assert bulletin["phrases"][1].startswith("Économies non calculables : la pratique d'arrosage")


def test_volume_reel_ignore_une_intervention_d_un_autre_espace(client, db):
    # Défense en profondeur : le volume saisi n'est repris que si l'intervention porte sur le même espace
    alice = creer_compte(client)
    espace, autre = creer_espace(client, alice), creer_espace(client, alice, nom="Autre")
    quand = datetime.combine(DIX_JOURS[2], time(12), tzinfo=UTC)
    intervention = Intervention(espace_id=autre["id"], type="arrosage", statut="terminee", volume_eau_l=99_000,
                                realisee_le=quand)
    db.add(intervention)
    db.flush()
    db.add(ActionIrrigation(espace_id=espace["id"], quantite_mm=2.0, timestamp=quand, intervention_id=intervention.id))
    db.commit()
    rapport = client.get(f"{API}/impact/", headers=alice, params={"du": "2026-07-01", "au": "2026-07-31"}).json()
    volumes = {e["espace_id"]: e["volume_reel_m3"] for e in rapport["espaces"]}
    assert volumes[espace["id"]] == 2.0 and volumes[autre["id"]] == 0


# --- Rapports au besoin : même périmètre au numérateur et au dénominateur -------------------------

def test_taux_de_couverture_exclut_un_espace_sans_bilan_fao56():
    # A : besoin 40 m³, 15 m³ versés ; B : bilans historiques seulement (besoin inconnu), 40 m³ versés.
    # Sans correction, 55 ÷ 40 = 137,5 % ; seule l'eau de A se rapporte au besoin de A : 37,5 %.
    a = donnees(1)
    b = donnees(2, jours=[historique(j) for j in DIX_JOURS], litres=40_000)
    for parametres in (MM_25, ParametresImpact()):
        impacts = impacts_periode([a, b], parametres, DIX_JOURS[0], DIX_JOURS[-1])
        assert impacts[1].besoin_mm is None and impacts[1].besoin_m3 is None
        assert impacts[1].taux_couverture_pct is None and impacts[1].recommande_m3 is None
        assert impacts[1].energie_kwh is None
        synthese = synthese_impact(impacts, parametres, 10)
        assert synthese.besoin_theorique.valeur == pytest.approx(40.0)
        assert synthese.volume_reel.valeur == pytest.approx(55.0)
        assert synthese.volume_reel_jours_bilan.valeur == pytest.approx(15.0)
        assert synthese.taux_couverture.valeur == pytest.approx(37.5)
        assert synthese.correction_climat.rapport_reel_besoin == pytest.approx(0.375)
        assert any("Aucun bilan FAO-56 sur la période pour 1 espace(s) (Espace 2)" in x
                   and "exclus du taux de couverture" in x for x in synthese.avertissements)
    # Référence en mm par semaine : la référence de B (non nulle) ne se rapporte pas au besoin de A
    synthese = synthese_impact(impacts_periode([a, b], MM_25, DIX_JOURS[0], DIX_JOURS[-1]), MM_25, 10)
    assert synthese.correction_climat.rapport_reference_besoin == pytest.approx(35.714 / 40, abs=1e-4)


def test_taux_de_couverture_ne_compte_que_les_jours_ayant_un_bilan():
    # Bilans FAO-56 sur 4 jours sur 10 (besoin 16 m³) ; 5 m³ versés un jour avec bilan, 20 m³ un jour sans
    partiel = donnees(1, jours=[jour_bilan(j) for j in DIX_JOURS[:4]],
                      volumes={DIX_JOURS[2]: 5_000, DIX_JOURS[8]: 20_000})
    impacts = impacts_periode([partiel], MM_25, DIX_JOURS[0], DIX_JOURS[-1])
    impact = impacts[0]
    assert impact.reel_m3 == pytest.approx(25.0) and impact.reel_jours_bilan_m3 == pytest.approx(5.0)
    assert impact.taux_couverture_pct == pytest.approx(5 / 16 * 100)
    # Référence des jours ayant un bilan : 25 mm/semaine × 4 jours ÷ 7 × 1 000 m²
    assert impact.reference_jours_bilan_m3 == pytest.approx(25 * 4 / 7)
    assert impact.reference_m3 == pytest.approx(25 * 10 / 7)
    synthese = synthese_impact(impacts, MM_25, 10)
    assert synthese.taux_couverture.valeur == pytest.approx(31.25)
    climat = synthese.correction_climat
    assert climat.rapport_reel_besoin == pytest.approx(5 / 16)
    assert climat.rapport_reference_besoin == pytest.approx(25 * 4 / 7 / 16)
    # Économies : toute la période (référence déclarée et réel des 10 jours)
    assert synthese.economies_m3.valeur == pytest.approx(25 * 10 / 7 - 25)
    # Couverture partielle signalée quel que soit le type de référence, avec l'eau laissée hors du rapport
    assert [x for x in synthese.avertissements if "une partie de la période" in x] == [
        "Bilans FAO-56 sur une partie de la période seulement pour 1 espace(s) (Espace 1) : le taux de couverture et "
        "les rapports au besoin ne comptent que les jours ayant un bilan (20 m³ versés les autres jours n'y entrent "
        "pas)."]
    assert "jours ayant un bilan FAO-56" in synthese.taux_couverture.methode
    assert "jours ayant un bilan FAO-56" in climat.methode


def test_reference_volume_annuel_rapportee_aux_jours_ayant_un_bilan():
    annuel = ParametresImpact(reference=ReferenceArrosage(REFERENCE_VOLUME_ANNUEL, 2140.0))
    espaces = [donnees(1, 1000, jours=[jour_bilan(j) for j in DIX_JOURS[:5]]), donnees(2, 1000)]
    impacts = impacts_periode(espaces, annuel, DIX_JOURS[0], DIX_JOURS[-1])
    # 2 140 m³ sur 214 jours de saison = 10 m³ par jour, 5 m³ par espace ; espace 1 : 5 jours avec bilan
    assert [i.reference_m3 for i in impacts] == pytest.approx([50.0, 50.0])
    assert [i.reference_jours_bilan_m3 for i in impacts] == pytest.approx([25.0, 50.0])
    synthese = synthese_impact(impacts, annuel, 10)
    # Besoin : 5 jours × 4 mm + 10 jours × 4 mm sur 1 000 m² = 60 m³
    assert synthese.correction_climat.rapport_reference_besoin == pytest.approx(75.0 / 60.0)


def test_rapport_impact_par_l_api_espace_sans_bilan_et_jours_sans_bilan(client, db):
    alice = creer_compte(client)
    parc_de_juillet(client, db, alice)                         # besoin 40 m³, 15 m³ versés
    square = creer_espace(client, alice, nom="Square", latitude=45.0)
    ajouter_arrosage(db, square["id"], DIX_JOURS[3], 40_000)   # aucun bilan : besoin inconnu
    definir_reference(client, alice, reference_arrosage={"type": "mm_semaine", "valeur": 25})
    rapport = client.get(f"{API}/impact/", headers=alice, params={"du": "2026-07-01", "au": "2026-07-10"}).json()
    synthese = rapport["synthese"]
    assert synthese["volume_reel"]["valeur"] == 55.0
    assert synthese["volume_reel_jours_bilan"]["valeur"] == 15.0
    assert synthese["volume_reel_jours_bilan"]["fiabilite"] == "mesure"
    assert synthese["taux_couverture"]["valeur"] == 37.5
    assert synthese["correction_climat"]["rapport_reference_besoin"] == pytest.approx(0.893, abs=1e-3)
    detail = {e["nom"]: e for e in rapport["espaces"]}
    assert detail["Square"]["besoin_m3"] is None and detail["Square"]["taux_couverture_pct"] is None
    assert detail["Square"]["volume_reel_jours_bilan_m3"] == 0 and detail["Square"]["volume_reel_m3"] == 40.0


# --- Droits, CSRF, débit, écritures concurrentes ---------------------------------------------------

def test_parametres_impact_exigent_une_connexion_et_l_en_tete_csrf(client):
    creer_compte(client)   # pose aussi le cookie de session sur le client
    corps = {"prix_m3_eur": 3}
    # Cookie seul, sans en-tête anti-CSRF : refusé ; avec l'en-tête : accepté
    assert client.put(f"{API}/organisations/moi/impact", json=corps).status_code == 403
    assert client.put(f"{API}/organisations/moi/impact", json=corps,
                      headers={"X-Requested-With": "greenguard"}).status_code == 200
    client.cookies.clear()
    assert client.put(f"{API}/organisations/moi/impact", json=corps).status_code == 401
    assert client.get(f"{API}/organisations/moi/impact").status_code == 401


def test_lectures_de_l_impact_limitees_par_utilisateur(client, db):
    from api.v1.endpoints.impact import LECTURES_PAR_MINUTE
    alice = creer_compte(client)
    lecteur = ajouter_membre(client, db, alice, "lecteur@example.com", LECTEUR)
    for i in range(LECTURES_PAR_MINUTE):
        route = f"{API}/impact/" if i % 2 else f"{API}/impact/bulletin"
        assert client.get(route, headers=lecteur).status_code == 200
    r = client.get(f"{API}/impact/", headers=lecteur)
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0
    assert client.get(f"{API}/impact/bulletin", headers=lecteur).status_code == 429
    # Compteur par utilisateur : les autres membres ne sont pas bloqués
    assert client.get(f"{API}/impact/", headers=alice).status_code == 200


def test_parametres_impact_n_ecrasent_pas_une_ecriture_concurrente(client, db):
    from application.use_cases.organisations import definir_parametres_impact, definir_regles_secheresse
    from domain.models import Organisation
    from infrastructure.database import SessionLocal
    from infrastructure.repositories.organisation_repository_impl import OrganisationRepositoryImpl

    creer_compte(client)
    organisation = db.query(Organisation).one()
    assert not (organisation.parametres or {}).get("secheresse")   # lu avant l'écriture concurrente
    autre = SessionLocal()
    try:
        concurrente = autre.get(Organisation, organisation.id)
        definir_regles_secheresse(OrganisationRepositoryImpl(autre), concurrente, {"arrosage": "test"})
    finally:
        autre.close()
    definir_parametres_impact(OrganisationRepositoryImpl(db), organisation, {"prix_m3_eur": 4.0})
    db.expire_all()
    parametres = db.get(Organisation, organisation.id).parametres
    assert parametres["impact"] == {"prix_m3_eur": 4.0}
    assert parametres.get("secheresse") == {"arrosage": "test"}   # écriture concurrente conservée
