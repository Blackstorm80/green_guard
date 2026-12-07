"""Import du patrimoine depuis un tableur : lecture, normalisation, géocodage (simulé), limites, droits, isolation."""
from datetime import date

import pytest
import requests

from domain.logic.import_espaces import (
    LIGNES_MAX,
    TAILLE_MAX_OCTETS,
    ImportImpossible,
    analyser_ligne,
    decoder,
    detecter_separateur,
    lire_date,
    lire_nombre,
    lire_tableau,
    normaliser_entete,
)
from domain.models import EspaceVert, ZoneIntelligente
from domain.ports.geocodage import DemandeGeocodage, GeocodageIndisponibleError, ResultatGeocodage
from infrastructure.services import geocodage as service
from tests.conftest import ajouter_membre, creer_compte, creer_espace

API = "/api/v1/espaces-verts"
AUJOURDHUI = date(2026, 12, 7)
ENTETE = "nom;adresse;commune;latitude;longitude;surface_m2;type_sol;source_eau;sensibilite\n"


def envoyer(client, headers, contenu, mode="apercu"):
    if isinstance(contenu, str):
        contenu = contenu.encode("utf-8")
    return client.post(f"{API}/import?mode={mode}", headers=headers,
                       files={"fichier": ("patrimoine.csv", contenu, "text/csv")})


def ligne(**cellules):
    return analyser_ligne(2, {"nom": "Square", **cellules}, AUJOURDHUI)


# --- Lecture du fichier ------------------------------------------------------------------------------------------

def test_entetes_normalises():
    assert normaliser_entete("Surface (m²)") == "surface_m2"
    assert normaliser_entete("Nom de l'espace") == "nom_de_l_espace"
    assert normaliser_entete("  Code Postal ") == "code_postal"


@pytest.mark.parametrize("texte, attendu", [
    ("1 200,5", 1200.5), ("1.200,5", 1200.5), ("1,200.5", 1200.5), ("45,764", 45.764), ("-1,55", -1.55),
    ("1200 m²", 1200.0), ("1 200", 1200.0), ("abc", None), ("", None), ("12,5,3", None), ("inf", None),
])
def test_nombres_francais_et_anglais(texte, attendu):
    assert lire_nombre(texte) == attendu


def test_dates():
    assert lire_date("2021-03-15") == (date(2021, 3, 15), False)
    assert lire_date("15/03/2021") == (date(2021, 3, 15), False)
    assert lire_date("2021-03-15 00:00:00") == (date(2021, 3, 15), False)      # cellule date d'Excel
    assert lire_date("2019") == (date(2019, 1, 1), True)
    assert lire_date("03/15/2021") == (None, False)                              # format américain refusé


def test_encodages():
    assert decoder("﻿nom;commune\nÉcole;Lyon".encode()) == ("nom;commune\nÉcole;Lyon", "utf-8")
    assert decoder("nom;commune\nÉcole;Lyon".encode("cp1252")) == ("nom;commune\nÉcole;Lyon", "windows-1252")
    with pytest.raises(ImportImpossible, match="classeur Excel"):
        decoder(b"PK\x03\x04contenu")
    with pytest.raises(ImportImpossible, match="UTF-16"):
        decoder("nom".encode("utf-16"))
    with pytest.raises(ImportImpossible, match="vide"):
        decoder(b"  \n ")
    with pytest.raises(ImportImpossible) as trop_gros:
        decoder(b"x" * (TAILLE_MAX_OCTETS + 1))
    assert trop_gros.value.trop_volumineux


def test_separateurs():
    assert detecter_separateur("nom;commune;surface") == ";"
    assert detecter_separateur("nom,commune,surface") == ","
    assert detecter_separateur("nom\tcommune") == "\t"
    assert detecter_separateur("nom") == ";"                                     # égalité : Excel français
    assert detecter_separateur('nom;"Parc, jardin";commune') == ";"


def test_colonnes_alias_inconnues_et_lignes():
    texte = ('Nom de l\'espace,Ville,Quartier,Remarques,Commune\n'
             '"Parc, le grand",Lyon,Nord,à voir,Bron\n\n'
             'Square,Lyon,,,\n')
    tableau = lire_tableau(texte, "utf-8")
    assert tableau.separateur == ","
    assert tableau.colonnes == {"nom": "Nom de l'espace", "commune": "Ville", "secteur": "Quartier"}
    assert tableau.colonnes_ignorees == ["Remarques", "Commune"]                 # Commune : déjà lue (Ville)
    assert tableau.lignes == [(2, {"nom": "Parc, le grand", "commune": "Lyon", "secteur": "Nord"}),
                              (4, {"nom": "Square", "commune": "Lyon", "secteur": ""})]


def test_fichiers_refuses_en_entier():
    with pytest.raises(ImportImpossible, match="Colonne « nom » introuvable"):
        lire_tableau("commune;surface\nLyon;12\n", "utf-8")
    with pytest.raises(ImportImpossible, match="Aucune ligne"):
        lire_tableau("nom;commune\n", "utf-8")
    with pytest.raises(ImportImpossible, match="Trop de lignes"):
        lire_tableau("nom\n" + "".join(f"E{i}\n" for i in range(LIGNES_MAX + 1)), "utf-8")


# --- Contrôle des lignes -----------------------------------------------------------------------------------------

def test_ligne_valide_avec_coordonnees():
    resultat = ligne(latitude="45,764", longitude="4,8357", surface_m2="1 200", type_sol="argile",
                     source_eau="Forage", sensibilite="École", code_postal="1000", type_espace="parc",
                     date_plantation="15/03/2021", secteur="Nord")
    assert resultat.valide and not resultat.avertissements
    assert resultat.origine_position == "fichier"
    assert resultat.valeurs == {
        "nom": "Square", "latitude": 45.764, "longitude": 4.8357, "surface_m2": 1200.0, "type_sol": "Argileux",
        "source_eau": "forage", "sensibilite": "ecole", "code_postal": "01000", "type_espace": "Parc",
        "date_plantation": date(2021, 3, 15), "secteur": "Nord",
    }


def test_longitude_negative_et_outre_mer_acceptees():
    # Ouest de la France : « - » en tête d'un nombre n'est pas une formule de tableur (seuls les textes sont visés)
    nantes = ligne(latitude="47,2184", longitude="-1,5536")
    assert nantes.valide and nantes.valeurs["longitude"] == -1.5536
    # Hors métropole : accepté (l'emprise de la métropole ne sert qu'à repérer une inversion)
    saint_denis = ligne(latitude="-20,8789", longitude="55,4481")
    assert saint_denis.valide and not saint_denis.avertissements


@pytest.mark.parametrize("cellules, message", [
    ({"latitude": "4,8357", "longitude": "45,764"}, "inversées"),
    ({"latitude": "6519206", "longitude": "842369"}, "Lambert 93"),
    ({"latitude": "45,7"}, "vont ensemble"),
    ({"latitude": "nord", "longitude": "4,8"}, "illisible"),
    ({}, "Position manquante"),
    ({"commune": "Lyon", "source_eau": "fontaine"}, "Source d'eau « fontaine » inconnue"),
    ({"commune": "Lyon", "sensibilite": "lycée"}, "Public sensible « lycée » inconnu"),
    ({"commune": "Lyon", "surface_m2": "grand"}, "Surface « grand » invalide"),
    ({"commune": "Lyon", "profondeur_racinaire": "0"}, "Profondeur racinaire « 0 » invalide"),
    ({"commune": "Lyon", "date_plantation": "2099-01-01"}, "impossible"),
    ({"commune": "Lyon", "date_plantation": "hier"}, "illisible"),
    ({"commune": "=HYPERLINK(\"http://x\")"}, "formule de tableur"),
    ({"commune": "Lyon", "secteur": "x" * 121}, "120 caractères au plus"),
])
def test_erreurs_de_ligne(cellules, message):
    resultat = ligne(**cellules)
    assert not resultat.valide
    assert any(message in erreur for erreur in resultat.erreurs), resultat.erreurs


def test_avertissements_et_nom_manquant():
    resultat = ligne(commune="Lyon", type_sol="tourbe", type_espace="Cimetière", code_postal="ABC",
                     date_plantation="2019")
    assert resultat.valide and resultat.a_geocoder
    assert len(resultat.avertissements) == 4                       # sol, type, code postal, année seule
    assert resultat.valeurs["type_espace"] == "Cimetière"          # conservé tel quel
    assert "type_sol" not in resultat.valeurs and resultat.valeurs["date_plantation"] == date(2019, 1, 1)
    sans_nom = analyser_ligne(3, {"nom": "", "commune": "Lyon"}, AUJOURDHUI)
    assert sans_nom.erreurs == ["Nom manquant."]


# --- API : aperçu puis validation --------------------------------------------------------------------------------

FICHIER = (ENTETE
           + "Parc des Tilleuls;;Lyon;45,764;4,8357;8500;Argileux;forage;aucune\n"
           + "Square Bellecour;Place Bellecour;Lyon;;;1200;Limoneux;reseau;ecole\n"
           + "Jardin sans lieu;;;;;300;;;\n")


def test_apercu_sans_ecriture(client, db, geocodage):
    alice = creer_compte(client)
    r = envoyer(client, alice, FICHIER)
    assert r.status_code == 200, r.text
    rapport = r.json()
    assert db.query(EspaceVert).count() == 0
    assert (rapport["mode"], rapport["encodage"], rapport["separateur"]) == ("apercu", "utf-8", "point-virgule")
    assert rapport["resume"] == {"total": 3, "valides": 2, "avec_erreur": 1, "avec_avertissement": 0, "crees": 0}
    tilleuls, bellecour, sans_lieu = rapport["lignes"]
    assert (tilleuls["numero"], tilleuls["origine_position"], tilleuls["geocodage_score"]) == (2, "fichier", None)
    assert (bellecour["origine_position"], bellecour["latitude"], bellecour["geocodage_score"]) == (
        "geocodage", 45.7576, 0.95)
    assert sans_lieu["statut"] == "erreur" and "Position manquante" in sans_lieu["erreurs"][0]
    # Un seul appel au géocodage, pour la seule ligne valide sans coordonnées
    assert [[d.cle for d in appel] for appel in geocodage.appels] == [["3"]]
    assert rapport["geocodage"]["demandes"] == 1 and rapport["geocodage"]["trouves"] == 1


def test_validation_cree_les_lignes_valides_et_les_zones(client, db):
    alice = creer_compte(client)
    r = envoyer(client, alice, FICHIER, mode="validation")
    assert r.status_code == 200, r.text
    rapport = r.json()
    assert rapport["resume"]["crees"] == 2
    crees = {e.nom: e for e in db.query(EspaceVert).all()}
    assert set(crees) == {"Parc des Tilleuls", "Square Bellecour"}
    bellecour = crees["Square Bellecour"]
    assert (bellecour.adresse, bellecour.ville, bellecour.geocodage_score, bellecour.sensibilite) == (
        "Place Bellecour", "Lyon", 0.95, "ecole")
    assert crees["Parc des Tilleuls"].geocodage_score is None and crees["Parc des Tilleuls"].source_eau == "forage"
    assert [l["espace_id"] for l in rapport["lignes"]] == [crees["Parc des Tilleuls"].id, bellecour.id, None]
    # Zones recalculées une fois pour le lot : chaque espace créé a sa zone
    assert db.query(ZoneIntelligente).count() >= 1
    assert all(e["zone_id"] for e in client.get(f"{API}/", headers=alice).json())
    # Le même fichier importé une deuxième fois ne crée aucun doublon
    deuxieme = envoyer(client, alice, FICHIER, mode="validation").json()
    assert deuxieme["resume"]["crees"] == 0
    assert all("existe déjà" in l["erreurs"][0] for l in deuxieme["lignes"][:2])
    assert db.query(EspaceVert).count() == 2


def test_doublons_dans_le_fichier_et_nom_existant(client):
    alice = creer_compte(client)
    creer_espace(client, alice, nom="Square Voltaire")
    r = envoyer(client, alice, "nom;latitude;longitude\nsquare voltaire;45,7;4,8\nParc;45,7;4,8\nPARC;45,7;4,8\n")
    erreurs = [l["erreurs"] for l in r.json()["lignes"]]
    assert "existe déjà" in erreurs[0][0] and erreurs[1] == []
    assert erreurs[2] == ["Même nom que la ligne 3 : ligne ignorée."]


def test_geocodage_score_faible_introuvable_commune_et_panne(client, db, geocodage):
    alice = creer_compte(client)
    geocodage.reponses = {
        "Rue floue|Lyon": ResultatGeocodage(trouve=True, latitude=45.7, longitude=4.8, score=0.41,
                                            libelle="Rue Flore 69003 Lyon", type_resultat="street", commune="Lyon"),
        "Nulle part|Lyon": ResultatGeocodage(trouve=False),
        "|Bron": ResultatGeocodage(trouve=True, latitude=45.73, longitude=4.91, score=0.9, libelle="Bron",
                                   type_resultat="municipality", commune="Bron"),
        "Place Bellecour|": ResultatGeocodage(trouve=True, latitude=45.7576, longitude=4.8317, score=0.97,
                                              libelle="Place Bellecour 69002 Lyon", type_resultat="street",
                                              commune="Lyon"),
    }
    fichier = ("nom;adresse;commune\nA;Rue floue;Lyon\nB;Nulle part;Lyon\nC;;Bron\nD;Place Bellecour;\n")
    lignes = envoyer(client, alice, fichier).json()["lignes"]
    assert "confiance faible (0,41)" in lignes[0]["avertissements"][0]
    assert lignes[1]["statut"] == "erreur" and "Adresse introuvable" in lignes[1]["erreurs"][0]
    assert "centre de la commune" in lignes[2]["avertissements"][0]
    assert lignes[3]["commune"] == "Lyon"                          # commune déduite de l'adresse trouvée

    geocodage.disponible = False
    rapport = envoyer(client, alice, "nom;adresse;commune;latitude;longitude\nA;Rue floue;Lyon;;\n"
                                     "E;;;45,7;4,8\n").json()
    assert rapport["geocodage"]["indisponible"] is True
    assert "Géocodage indisponible" in rapport["lignes"][0]["erreurs"][0]
    assert rapport["lignes"][1]["statut"] == "valide"              # les coordonnées du fichier suffisent


def test_fichier_windows_1252_virgule(client, db):
    alice = creer_compte(client)
    contenu = "Nom,Commune,Latitude,Longitude\nSquare de l'Église,Bourg-en-Bresse,\"46,2\",\"5,22\"\n".encode("cp1252")
    rapport = envoyer(client, alice, contenu, mode="validation").json()
    assert (rapport["encodage"], rapport["separateur"]) == ("windows-1252", "virgule")
    assert db.query(EspaceVert).one().nom == "Square de l'Église"


def test_fichiers_refuses(client):
    alice = creer_compte(client)
    assert envoyer(client, alice, b"nom\n" + b"x" * TAILLE_MAX_OCTETS).status_code == 413
    excel = envoyer(client, alice, b"PK\x03\x04xlsx")
    assert excel.status_code == 422 and "CSV" in excel.json()["detail"]
    assert envoyer(client, alice, "commune\nLyon\n").status_code == 422
    sans_fichier = client.post(f"{API}/import", headers=alice)
    assert sans_fichier.status_code == 422


def test_droits_isolation_et_limite(client, db):
    alice = creer_compte(client)
    bob = creer_compte(client, "bob@example.com")
    creer_espace(client, bob, nom="Parc commun")
    for role in ("technicien", "lecteur"):
        membre = ajouter_membre(client, db, alice, f"{role}@example.com", role)
        assert envoyer(client, membre, FICHIER).status_code == 403
        assert client.get(f"{API}/import/modele.csv", headers=membre).status_code == 403
    gestion = ajouter_membre(client, db, alice, "gestion@example.com", "gestionnaire")
    # Le nom d'un espace de Bob n'est pas un doublon pour l'organisation d'Alice
    rapport = envoyer(client, gestion, "nom;latitude;longitude\nParc commun;45,7;4,8\n", mode="validation").json()
    assert rapport["resume"]["crees"] == 1
    assert [e["nom"] for e in client.get(f"{API}/", headers=bob).json()] == ["Parc commun"]
    assert len(client.get(f"{API}/", headers=alice).json()) == 1
    # 20 analyses par organisation et par 10 minutes (la validation précédente en était une)
    for _ in range(19):
        assert envoyer(client, alice, "nom;commune\nX;Lyon\n").status_code == 200
    assert envoyer(client, alice, "nom;commune\nX;Lyon\n").status_code == 429
    assert envoyer(client, bob, "nom;commune\nX;Lyon\n").status_code == 200   # autre organisation


def test_modele_telechargeable_et_importable(client):
    alice = creer_compte(client)
    r = client.get(f"{API}/import/modele.csv", headers=alice)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "modele_import_espaces.csv" in r.headers["content-disposition"]
    assert r.content.startswith("﻿".encode()) and "nom;adresse;code_postal;commune" in r.text
    rapport = envoyer(client, alice, r.content).json()
    assert rapport["resume"]["valides"] == 2 and rapport["colonnes_ignorees"] == []


def test_position_corrigee_a_la_main_perd_son_score(client, db):
    alice = creer_compte(client)
    envoyer(client, alice, "nom;adresse;commune\nSquare;Place Bellecour;Lyon\n", mode="validation")
    espace = client.get(f"{API}/", headers=alice).json()[0]
    assert espace["geocodage_score"] == 0.95 and espace["adresse"] == "Place Bellecour"
    r = client.put(f"{API}/{espace['id']}", headers=alice, json={"latitude": 45.76})
    assert r.json()["geocodage_score"] is None
    assert client.put(f"{API}/{espace['id']}", headers=alice, json={"nom": "Square 2"}).json()["adresse"] == (
        "Place Bellecour")


# --- Client du géocodage de l'IGN (réseau simulé) ----------------------------------------------------------------

REPONSE_IGN = ("cle,adresse,commune,code_postal,latitude,longitude,result_label,result_score,result_type,"
               "result_city,result_status\n"
               "2,Place Bellecour,Lyon,69002,45.757597,4.831662,Place Bellecour 69002 Lyon,0.9673,street,Lyon,ok\n"
               "3,1 rue inexistante,Qwertyville,,,,,,,,not-found\n")


class Reponse:
    def __init__(self, statut=200, texte=REPONSE_IGN):
        self.status_code, self.content = statut, texte.encode()


@pytest.fixture
def ign(monkeypatch):
    service.vider_cache()
    appels = []

    def poster(url, **kwargs):
        appels.append((url, kwargs))
        reponse = appels_reponses.pop(0)
        if isinstance(reponse, Exception):
            raise reponse
        return reponse

    appels_reponses: list = []
    monkeypatch.setattr(service.requests, "post", poster)
    yield appels, appels_reponses
    service.vider_cache()


DEMANDES = [DemandeGeocodage("2", "Place Bellecour", "Lyon", "69002"), DemandeGeocodage("3", "1 rue inexistante",
                                                                                         "Qwertyville")]


def test_client_ign_lot_et_cache(ign):
    appels, reponses = ign
    reponses.append(Reponse())
    geocodeur = service.GeocodageGeoplateforme(url="https://ign.example/geocodage/")
    resultats = geocodeur.geocoder(DEMANDES)
    assert resultats["2"] == ResultatGeocodage(trouve=True, latitude=45.757597, longitude=4.831662, score=0.9673,
                                               libelle="Place Bellecour 69002 Lyon", type_resultat="street",
                                               commune="Lyon")
    assert resultats["3"] == ResultatGeocodage(trouve=False)
    url, options = appels[0]
    assert url == "https://ign.example/geocodage/search/csv"
    assert options["allow_redirects"] is False
    assert ("columns", "adresse") in options["data"] and ("postcode", "code_postal") in options["data"]
    envoye = options["files"]["data"][1].decode()
    assert envoye.splitlines()[0] == "cle,adresse,commune,code_postal" and "2,Place Bellecour,Lyon,69002" in envoye
    # Mêmes adresses : servies par le cache, aucun nouvel appel (aperçu puis validation)
    assert geocodeur.geocoder(DEMANDES)["2"].trouve and len(appels) == 1


@pytest.mark.parametrize("panne", [Reponse(statut=503), requests.ConnectTimeout("délai"),
                                   Reponse(texte="erreur,inattendue\n1,2\n")])
def test_client_ign_panne_jamais_mise_en_cache(ign, panne):
    appels, reponses = ign
    reponses.extend([panne, Reponse()])
    geocodeur = service.GeocodageGeoplateforme(url="https://ign.example/geocodage")
    with pytest.raises(GeocodageIndisponibleError):
        geocodeur.geocoder(DEMANDES)
    assert geocodeur.geocoder(DEMANDES)["2"].trouve and len(appels) == 2
