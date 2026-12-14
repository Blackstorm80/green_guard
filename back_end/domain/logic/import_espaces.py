"""Import du patrimoine depuis un tableur (CSV) : lecture du fichier, reconnaissance des colonnes, normalisation et
contrôle de chaque ligne. Calculs purs : ni base, ni réseau (le géocodage est demandé par le cas d'usage).

- Fichier : UTF-8 (avec ou sans BOM) ou Windows-1252 (CSV d'Excel en français), séparateur « ; », « , » ou
  tabulation détecté sur la ligne d'en-tête ; 2 Mo et 2 000 lignes au plus. Un classeur Excel (.xlsx, .xls) est
  refusé avec la marche à suivre.
- Colonnes reconnues sans tenir compte de la casse, des accents ni de la ponctuation (« Surface (m²) » vaut
  surface_m2) et sous quelques noms usuels (ville pour commune, quartier pour secteur…) ; colonnes inconnues
  ignorées et signalées. Seule la colonne « nom » est obligatoire.
- Chaque ligne reçoit ses valeurs normalisées, ses erreurs (ligne non importée) et ses avertissements (ligne
  importée, à vérifier). Rien n'est deviné : une source d'eau ou un public sensible non reconnus sont des erreurs
  (ils changent les restrictions sécheresse et les priorités canicule) ; un sol non reconnu est ignoré (réserve
  moyenne) et un type d'espace inconnu est conservé tel quel, avec un avertissement.
- Position : latitude et longitude du fichier (degrés décimaux WGS84), sinon géocodage de l'adresse et de la
  commune. Latitude et longitude inversées, ou coordonnées Lambert 93 dans ces colonnes, sont des erreurs.
- Un texte commençant par =, +, -, @ est refusé (formule de tableur, domain/logic/tableur.py).
- Un nom déjà porté par un espace actif de l'organisation, ou par une ligne précédente du fichier, est une erreur :
  importer deux fois le même fichier ne crée pas de doublons.
"""
from __future__ import annotations

import csv
import io
import math
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from domain.logic.canicule import AUCUNE, AUTRE, CRECHE, ECOLE, EHPAD, HOPITAL
from domain.logic.secheresse import FORAGE, RECUPERATION, RESEAU, RIVIERE
from domain.logic.tableur import ressemble_a_une_formule
from domain.ports.geocodage import DemandeGeocodage, ResultatGeocodage

TAILLE_MAX_OCTETS = 2 * 1024 * 1024
LIGNES_MAX = 2000
COLONNES_MAX = 60
LONGUEUR_CELLULE_MAX = 500
# Score de la Base Adresse Nationale (0 à 1) sous lequel la position trouvée est signalée « à vérifier »
SEUIL_SCORE_FAIBLE = 0.6
SURFACE_MAX_M2 = 50_000_000          # 5 000 ha : au-delà, erreur de saisie probable
PROFONDEUR_MAX_CM = 500
# Emprise de la France métropolitaine (degrés) : sert seulement à repérer latitude et longitude inversées
LAT_METROPOLE = (41.0, 51.5)
LON_METROPOLE = (-5.5, 10.0)

SEPARATEURS = (";", ",", "\t")
NOMS_SEPARATEURS = {";": "point-virgule", ",": "virgule", "\t": "tabulation"}
UTF8, WINDOWS_1252 = "utf-8", "windows-1252"
FICHIER, GEOCODAGE = "fichier", "geocodage"

# Colonne canonique → noms acceptés (normalisés par normaliser_entete)
ALIAS_COLONNES: dict[str, tuple[str, ...]] = {
    "nom": ("nom", "nom_espace", "nom_de_l_espace", "nom_espace_vert", "espace", "espace_vert", "nom_du_site",
            "site", "name"),
    "adresse": ("adresse", "adresse_postale", "voie", "rue", "address"),
    "code_postal": ("code_postal", "cp", "codepostal", "postcode"),
    "commune": ("commune", "ville", "localite", "city"),
    "latitude": ("latitude", "lat"),
    "longitude": ("longitude", "lon", "lng", "long"),
    "surface_m2": ("surface_m2", "surface", "superficie", "superficie_m2", "surface_en_m2"),
    "type_espace": ("type_espace", "type", "type_d_espace", "categorie", "typologie"),
    "type_sol": ("type_sol", "type_de_sol", "sol", "texture", "texture_du_sol"),
    "profondeur_racinaire": ("profondeur_racinaire", "profondeur_racinaire_cm", "profondeur_des_racines",
                             "profondeur_racines"),
    "source_eau": ("source_eau", "source_d_eau", "ressource", "ressource_en_eau", "origine_de_l_eau"),
    "date_plantation": ("date_plantation", "date_de_plantation", "plantation", "annee_de_plantation",
                        "annee_plantation"),
    "sensibilite": ("sensibilite", "public_sensible", "public"),
    "secteur": ("secteur", "quartier", "zone"),
}
LIBELLES_COLONNES = {
    "nom": "Nom", "adresse": "Adresse", "code_postal": "Code postal", "commune": "Commune", "latitude": "Latitude",
    "longitude": "Longitude", "surface_m2": "Surface", "type_espace": "Type d'espace", "type_sol": "Type de sol",
    "profondeur_racinaire": "Profondeur racinaire", "source_eau": "Source d'eau",
    "date_plantation": "Date de plantation", "sensibilite": "Public sensible", "secteur": "Secteur",
}
# Longueur maximale des textes (mêmes bornes que l'API de création d'un espace)
LONGUEURS_TEXTE = {"nom": 120, "adresse": 200, "commune": 120, "secteur": 120, "type_espace": 50}

TYPES_ESPACE = ("Parc", "Jardin", "Square", "Toiture", "Rue")
SOLS = {
    "argileux": "Argileux", "argile": "Argileux", "argileuse": "Argileux",
    "limoneux": "Limoneux", "limon": "Limoneux", "limoneuse": "Limoneux",
    "sableux": "Sableux", "sable": "Sableux", "sableuse": "Sableux",
    "limon argileux": "Limon-Argileux", "limono argileux": "Limon-Argileux", "argilo limoneux": "Limon-Argileux",
}
SOURCES = {
    "reseau": RESEAU, "reseau d eau potable": RESEAU, "eau potable": RESEAU, "aep": RESEAU,
    "forage": FORAGE, "forage nappe": FORAGE, "nappe": FORAGE, "puits": FORAGE, "eau souterraine": FORAGE,
    "riviere": RIVIERE, "riviere ou canal": RIVIERE, "canal": RIVIERE, "cours d eau": RIVIERE,
    "eau superficielle": RIVIERE,
    "recuperation": RECUPERATION, "eau de recuperation": RECUPERATION, "eau de pluie": RECUPERATION,
    "pluie": RECUPERATION, "cuve": RECUPERATION,
}
SENSIBILITES = {
    "aucune": AUCUNE, "aucun": AUCUNE, "non": AUCUNE, "aucun public sensible": AUCUNE,
    "ecole": ECOLE, "groupe scolaire": ECOLE, "creche": CRECHE, "ehpad": EHPAD, "maison de retraite": EHPAD,
    "hopital": HOPITAL, "clinique": HOPITAL, "autre": AUTRE, "autre public sensible": AUTRE,
}

ENTETES_MODELE = ("nom", "adresse", "code_postal", "commune", "latitude", "longitude", "surface_m2", "type_espace",
                  "type_sol", "profondeur_racinaire", "source_eau", "date_plantation", "sensibilite", "secteur")
EXEMPLES_MODELE = (
    ("Square Bellecour", "Place Bellecour", "69002", "Lyon", "", "", "1200", "Square", "Limoneux", "", "reseau",
     "2021-03-15", "ecole", "Presqu'île"),
    ("Parc des Tilleuls", "", "", "Lyon", "45,764", "4,8357", "8500", "Parc", "Argileux", "50", "forage", "",
     "aucune", "Nord"),
)


class ImportImpossible(Exception):
    """Fichier refusé en entier (illisible, trop gros, sans colonne « nom »…) ; message destiné à l'utilisateur."""

    def __init__(self, message: str, trop_volumineux: bool = False):
        super().__init__(message)
        self.trop_volumineux = trop_volumineux


@dataclass
class Tableau:
    encodage: str
    separateur: str
    colonnes: dict[str, str]                       # colonne canonique → en-tête d'origine
    colonnes_ignorees: list[str]
    lignes: list[tuple[int, dict[str, str]]]       # (numéro de ligne dans le fichier, cellules par colonne)


@dataclass
class LigneImport:
    numero: int
    valeurs: dict = field(default_factory=dict)
    erreurs: list[str] = field(default_factory=list)
    avertissements: list[str] = field(default_factory=list)
    origine_position: str | None = None            # FICHIER ou GEOCODAGE
    geocodage_score: float | None = None
    geocodage_libelle: str | None = None

    @property
    def valide(self) -> bool:
        return not self.erreurs

    @property
    def a_geocoder(self) -> bool:
        return self.valide and self.valeurs.get("latitude") is None and bool(
            self.valeurs.get("adresse") or self.valeurs.get("commune"))


# --- Fichier ---------------------------------------------------------------------------------------------------

def decoder(contenu: bytes) -> tuple[str, str]:
    """(texte, encodage) ; UTF-8 d'abord (un fichier Windows-1252 accentué n'est jamais de l'UTF-8 valide)."""
    if len(contenu) > TAILLE_MAX_OCTETS:
        raise ImportImpossible("Fichier trop volumineux : 2 Mo au plus (découpez-le en plusieurs fichiers).",
                               trop_volumineux=True)
    if not contenu.strip():
        raise ImportImpossible("Le fichier est vide.")
    if contenu.startswith((b"PK\x03\x04", b"\xd0\xcf\x11\xe0")):
        raise ImportImpossible("C'est un classeur Excel : enregistrez-le au format CSV (« CSV UTF-8 » ou « CSV "
                               "(séparateur : point-virgule) »), puis importez ce fichier CSV.")
    if contenu.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\x00" in contenu:
        raise ImportImpossible("Fichier illisible : enregistrez-le en « CSV UTF-8 » (le format texte Unicode "
                               "UTF-16 et les fichiers binaires ne sont pas acceptés).")
    try:
        return contenu.decode("utf-8-sig"), UTF8
    except UnicodeDecodeError:
        pass
    try:
        return contenu.decode("cp1252"), WINDOWS_1252
    except UnicodeDecodeError as exc:
        raise ImportImpossible("Encodage non reconnu : enregistrez le fichier en « CSV UTF-8 ».") from exc


def detecter_separateur(entete: str) -> str:
    """Le séparateur qui découpe la ligne d'en-tête en le plus de colonnes (« ; » à égalité : Excel français)."""
    return max(SEPARATEURS, key=lambda s: (len(next(csv.reader([entete], delimiter=s))), s == ";"))


def _sans_accents(texte: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texte) if not unicodedata.combining(c))


def normaliser_entete(texte: str) -> str:
    """« Surface (m²) » → surface_m2 ; « Nom de l'espace » → nom_de_l_espace."""
    return re.sub(r"[^a-z0-9]+", "_", _sans_accents(texte).lower()).strip("_")


def _cle(texte: str) -> str:
    """Valeur comparable : sans casse, sans accents, ponctuation réduite à des espaces."""
    return re.sub(r"[^a-z0-9]+", " ", _sans_accents(texte).lower()).strip()


_COLONNE_PAR_ALIAS = {alias: canon for canon, alias_ in ALIAS_COLONNES.items() for alias in alias_}


def lire_tableau(texte: str, encodage: str) -> Tableau:
    premiere = next((ligne for ligne in texte.splitlines() if ligne.strip()), None)
    if premiere is None:
        raise ImportImpossible("Le fichier est vide.")
    separateur = detecter_separateur(premiere)
    entetes: list[str] | None = None
    lignes: list[tuple[int, list[str]]] = []
    lecteur = csv.reader(io.StringIO(texte, newline=""), delimiter=separateur)
    try:
        for cellules in lecteur:
            if not any(c.strip() for c in cellules):
                continue
            if entetes is None:
                entetes = cellules
                continue
            if len(lignes) >= LIGNES_MAX:
                raise ImportImpossible(f"Trop de lignes : {LIGNES_MAX} espaces au plus par import "
                                       "(découpez le fichier).")
            lignes.append((lecteur.line_num, cellules))
    except csv.Error as exc:
        raise ImportImpossible(f"Fichier CSV mal formé (ligne {lecteur.line_num}) : vérifiez les guillemets.") from exc
    if len(entetes) > COLONNES_MAX:
        raise ImportImpossible(f"Trop de colonnes ({len(entetes)}, {COLONNES_MAX} au plus).")

    correspondance: dict[str, int] = {}
    ignorees: list[str] = []
    for index, entete in enumerate(entetes):
        canon = _COLONNE_PAR_ALIAS.get(normaliser_entete(entete))
        if canon and canon not in correspondance:
            correspondance[canon] = index
        elif entete.strip():
            ignorees.append(entete.strip())
    if "nom" not in correspondance:
        raise ImportImpossible("Colonne « nom » introuvable : la première ligne doit contenir les noms des colonnes "
                               "(nom, adresse, commune, latitude, longitude…). Partez du modèle à télécharger.")
    if not lignes:
        raise ImportImpossible("Aucune ligne à importer sous la ligne d'en-tête.")
    return Tableau(
        encodage=encodage, separateur=separateur,
        colonnes={canon: entetes[index].strip() for canon, index in correspondance.items()},
        colonnes_ignorees=ignorees,
        lignes=[(numero, {canon: (cellules[index].strip() if index < len(cellules) else "")
                          for canon, index in correspondance.items()}) for numero, cellules in lignes],
    )


# --- Valeurs -----------------------------------------------------------------------------------------------------

_NOMBRE = re.compile(r"^([-+]?[0-9][0-9.,]*)\s*(m²|m2|cm|m)?$", re.IGNORECASE)


def lire_nombre(texte: str) -> float | None:
    """« 1 200,5 », « 1200.5 », « 1.200,5 », « 45,764 », « 1200 m² » ; None si ce n'est pas un nombre."""
    compact = re.sub(r"[\s  ]", "", texte)
    trouve = _NOMBRE.match(compact)
    if not trouve:
        return None
    chiffres = trouve.group(1)
    if "," in chiffres and "." in chiffres:
        decimal = "," if chiffres.rfind(",") > chiffres.rfind(".") else "."
        chiffres = chiffres.replace("." if decimal == "," else ",", "").replace(",", ".")
    else:
        chiffres = chiffres.replace(",", ".")
    try:
        valeur = float(chiffres)
    except ValueError:
        return None
    return valeur if math.isfinite(valeur) else None


def lire_date(texte: str) -> tuple[date | None, bool]:
    """(date, année seule) : AAAA-MM-JJ, JJ/MM/AAAA, JJ-MM-AAAA, JJ.MM.AAAA, ou AAAA (1er janvier retenu)."""
    texte = texte.strip()
    if re.fullmatch(r"\d{4}", texte):
        return date(int(texte), 1, 1), True
    texte = texte[:10] if re.match(r"\d{4}-\d{2}-\d{2}[ T]", texte) else texte
    for format_ in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(texte, format_).date(), False
        except ValueError:
            continue
    return None, False


def _dans(valeur: float, bornes: tuple[float, float]) -> bool:
    return bornes[0] <= valeur <= bornes[1]


def _formater(nombre: float) -> str:
    return f"{nombre:.2f}".replace(".", ",")


def analyser_ligne(numero: int, cellules: dict[str, str], aujourd_hui: date) -> LigneImport:
    ligne = LigneImport(numero=numero)
    valeurs, erreurs, avertissements = ligne.valeurs, ligne.erreurs, ligne.avertissements

    for colonne, texte in cellules.items():
        if len(texte) > LONGUEUR_CELLULE_MAX:
            erreurs.append(f"{LIBELLES_COLONNES[colonne]} : {LONGUEUR_CELLULE_MAX} caractères au plus.")
            return ligne

    # Textes libres
    for colonne, longueur in LONGUEURS_TEXTE.items():
        texte = cellules.get(colonne, "")
        if not texte:
            continue
        if ressemble_a_une_formule(texte):
            erreurs.append(f"{LIBELLES_COLONNES[colonne]} commence par « {texte[0].strip() or 'une tabulation'} » : "
                           "refusé (formule de tableur).")
        elif len(texte) > longueur:
            erreurs.append(f"{LIBELLES_COLONNES[colonne]} : {longueur} caractères au plus.")
        else:
            valeurs[colonne] = texte
    if not cellules.get("nom"):
        erreurs.append("Nom manquant.")

    # Code postal : 4 chiffres = zéro initial perdu par le tableur (01000 → 1000)
    code_postal = re.sub(r"\s", "", cellules.get("code_postal", ""))
    if code_postal:
        if re.fullmatch(r"\d{4,5}", code_postal):
            valeurs["code_postal"] = code_postal.zfill(5)
        else:
            avertissements.append(f"Code postal « {code_postal} » ignoré (5 chiffres attendus).")

    # Position
    texte_lat, texte_lon = cellules.get("latitude", ""), cellules.get("longitude", "")
    if texte_lat or texte_lon:
        latitude, longitude = lire_nombre(texte_lat), lire_nombre(texte_lon)
        if not texte_lat or not texte_lon:
            erreurs.append("Latitude et longitude vont ensemble : renseignez les deux, ou aucune (adresse).")
        elif latitude is None or longitude is None:
            erreurs.append("Latitude ou longitude illisible : nombre en degrés décimaux attendu (ex. 45,764).")
        elif not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            erreurs.append("Coordonnées hors bornes : degrés décimaux WGS84 attendus (ex. 45,764 et 4,8357), "
                           "pas des coordonnées Lambert 93.")
        elif (not (_dans(latitude, LAT_METROPOLE) and _dans(longitude, LON_METROPOLE))
              and _dans(longitude, LAT_METROPOLE) and _dans(latitude, LON_METROPOLE)):
            erreurs.append("Latitude et longitude semblent inversées : vérifiez les colonnes.")
        else:
            valeurs["latitude"], valeurs["longitude"] = latitude, longitude
            ligne.origine_position = FICHIER
    elif not (valeurs.get("adresse") or valeurs.get("commune")):
        erreurs.append("Position manquante : renseignez latitude et longitude, ou une adresse et une commune.")

    # Nombres
    texte = cellules.get("surface_m2", "")
    if texte:
        surface = lire_nombre(texte)
        if surface is None or not 0 <= surface <= SURFACE_MAX_M2:
            erreurs.append(f"Surface « {texte} » invalide : nombre de m² attendu.")
        else:
            valeurs["surface_m2"] = surface
    texte = cellules.get("profondeur_racinaire", "")
    if texte:
        profondeur = lire_nombre(texte)
        if profondeur is None or not 0 < profondeur <= PROFONDEUR_MAX_CM:
            erreurs.append(f"Profondeur racinaire « {texte} » invalide : de 1 à {PROFONDEUR_MAX_CM} cm.")
        else:
            valeurs["profondeur_racinaire"] = profondeur

    # Listes fermées
    texte = cellules.get("type_espace", "")
    if texte and "type_espace" in valeurs:
        connu = next((t for t in TYPES_ESPACE if _cle(t) == _cle(texte)), None)
        if connu:
            valeurs["type_espace"] = connu
        elif not cellules.get("profondeur_racinaire"):
            avertissements.append(f"Type d'espace « {texte} » inconnu ({', '.join(TYPES_ESPACE)}) : profondeur "
                                  "racinaire par défaut.")
    texte = cellules.get("type_sol", "")
    if texte:
        sol = SOLS.get(_cle(texte))
        if sol:
            valeurs["type_sol"] = sol
        else:
            avertissements.append(f"Sol « {texte} » non reconnu (Argileux, Limoneux, Limon-Argileux, Sableux) : "
                                  "réserve en eau calculée avec une valeur moyenne.")
    texte = cellules.get("source_eau", "")
    if texte:
        source = SOURCES.get(_cle(texte))
        if source:
            valeurs["source_eau"] = source
        else:
            erreurs.append(f"Source d'eau « {texte} » inconnue : reseau, forage, riviere ou recuperation.")
    texte = cellules.get("sensibilite", "")
    if texte:
        sensibilite = SENSIBILITES.get(_cle(texte))
        if sensibilite:
            valeurs["sensibilite"] = sensibilite
        else:
            erreurs.append(f"Public sensible « {texte} » inconnu : aucune, ecole, creche, ehpad, hopital ou autre.")

    texte = cellules.get("date_plantation", "")
    if texte:
        plantee, annee_seule = lire_date(texte)
        if plantee is None:
            erreurs.append(f"Date de plantation « {texte} » illisible : AAAA-MM-JJ ou JJ/MM/AAAA attendu.")
        elif plantee > aujourd_hui + timedelta(days=1) or plantee.year < 1800:
            erreurs.append(f"Date de plantation « {texte} » impossible (future ou antérieure à 1800).")
        else:
            valeurs["date_plantation"] = plantee
            if annee_seule:
                avertissements.append(f"Année de plantation seule : le 1er janvier {plantee.year} est retenu.")
    return ligne


def marquer_doublons(lignes: list[LigneImport], noms_existants: set[str]) -> None:
    """Nom déjà porté par un espace actif (comparé sans casse ni accents) ou par une ligne précédente : erreur."""
    existants = {_cle(nom) for nom in noms_existants}
    vus: dict[str, int] = {}
    for ligne in lignes:
        nom = ligne.valeurs.get("nom")
        if not nom:
            continue
        cle = _cle(nom)
        if cle in existants:
            ligne.erreurs.append(f"Un espace « {nom} » existe déjà dans votre patrimoine : ligne ignorée.")
        elif cle in vus:
            ligne.erreurs.append(f"Même nom que la ligne {vus[cle]} : ligne ignorée.")
        else:
            vus[cle] = ligne.numero


# --- Géocodage ---------------------------------------------------------------------------------------------------

def demande_geocodage(ligne: LigneImport) -> DemandeGeocodage:
    v = ligne.valeurs
    return DemandeGeocodage(cle=str(ligne.numero), adresse=v.get("adresse"), commune=v.get("commune"),
                            code_postal=v.get("code_postal"))


def appliquer_geocodage(ligne: LigneImport, resultat: ResultatGeocodage | None) -> None:
    if resultat is None or not resultat.trouve or resultat.latitude is None or resultat.longitude is None:
        ligne.erreurs.append("Adresse introuvable : précisez l'adresse et la commune, ou renseignez latitude et "
                             "longitude.")
        return
    ligne.valeurs["latitude"], ligne.valeurs["longitude"] = resultat.latitude, resultat.longitude
    if not ligne.valeurs.get("commune") and resultat.commune:
        ligne.valeurs["commune"] = resultat.commune[:LONGUEURS_TEXTE["commune"]]
    ligne.origine_position = GEOCODAGE
    ligne.geocodage_score = round(resultat.score, 2) if resultat.score is not None else None
    ligne.geocodage_libelle = resultat.libelle
    if resultat.type_resultat == "municipality":
        ligne.avertissements.append(f"Position au centre de la commune ({resultat.libelle}) : précisez l'adresse "
                                    "ou les coordonnées.")
    elif ligne.geocodage_score is not None and ligne.geocodage_score < SEUIL_SCORE_FAIBLE:
        ligne.avertissements.append(f"Adresse trouvée avec une confiance faible ({_formater(ligne.geocodage_score)}) "
                                    f": « {resultat.libelle} ». Vérifiez la position.")


def geocodage_indisponible(ligne: LigneImport) -> None:
    ligne.erreurs.append("Géocodage indisponible pour le moment : renseignez latitude et longitude, ou réessayez "
                         "plus tard.")


# --- Création ----------------------------------------------------------------------------------------------------

def champs_espace(ligne: LigneImport) -> dict:
    """Champs de l'espace à créer (ligne valide) ; les valeurs absentes gardent les défauts du modèle."""
    v = ligne.valeurs
    champs = {
        "nom": v.get("nom"), "latitude": v.get("latitude"), "longitude": v.get("longitude"),
        "ville": v.get("commune"), "zone": v.get("secteur"), "adresse": v.get("adresse"),
        "code_postal": v.get("code_postal"), "surface_m2": v.get("surface_m2"), "type_espace": v.get("type_espace"),
        "type_sol": v.get("type_sol"), "profondeur_racinaire": v.get("profondeur_racinaire"),
        "source_eau": v.get("source_eau"), "date_plantation": v.get("date_plantation"),
        "sensibilite": v.get("sensibilite"), "geocodage_score": ligne.geocodage_score,
    }
    return {cle: valeur for cle, valeur in champs.items() if valeur is not None}


def modele_csv() -> str:
    """Modèle à télécharger : en-têtes reconnus et deux exemples (avec adresse, avec coordonnées)."""
    tampon = io.StringIO()
    ecrivain = csv.writer(tampon, delimiter=";", lineterminator="\r\n")
    ecrivain.writerow(ENTETES_MODELE)
    ecrivain.writerows(EXEMPLES_MODELE)
    return tampon.getvalue()
