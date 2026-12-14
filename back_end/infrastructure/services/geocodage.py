"""Géocodage des adresses par la Géoplateforme de l'IGN (Base Adresse Nationale), sans clé.

Points d'entrée vérifiés le 7 décembre 2026 sur la spécification OpenAPI du service
(https://data.geopf.fr/geocodage/openapi.yaml, « API Géoplateforme - Géocodage », Licence ouverte 2.0) et par un
appel réel :
- géocodage par lot synchrone : POST {GEOCODAGE_URL}/search/csv, multipart/form-data :
  data (fichier CSV, 50 Mo au plus), columns (colonnes concaténées pour la recherche, champ répété), postcode
  (colonne du code postal servant de filtre), indexes (address), result_columns (colonnes ajoutées, champ répété) ;
- réponse 200 text/csv : lignes d'origine conservées, plus latitude, longitude, result_label, result_score (0 à 1),
  result_type (housenumber, street, locality, municipality), result_city et result_status (ok, not-found,
  skipped, error) ;
- usage limité à 50 requêtes par seconde et par adresse IP (guide du service sur cartes.gouv.fr) : un import
  envoie UNE requête pour tout le fichier.
L'ancien point d'entrée api-adresse.data.gouv.fr a été transféré à l'IGN (redirection, puis arrêt en janvier 2026).

Cache par adresse (24 h) : l'aperçu puis la validation d'un même fichier ne géocodent qu'une fois. Une panne n'est
jamais mise en cache. Aucune redirection n'est suivie : l'URL est fixée par l'exploitant (config).
"""
import csv
import io
import logging
import math
import time
from collections.abc import Sequence
from threading import Lock

import requests

from config import settings
from domain.ports.geocodage import DemandeGeocodage, GeocodageIndisponibleError, IGeocodageService, ResultatGeocodage

logger = logging.getLogger(__name__)

COLONNES_RESULTAT = ("latitude", "longitude", "result_label", "result_score", "result_type", "result_city",
                     "result_status")
CACHE_TTL_S = 24 * 3600
CACHE_MAX_ENTREES = 5000
TAILLE_MAX_REPONSE = 10 * 1024 * 1024

_cache: dict[tuple, tuple[float, ResultatGeocodage]] = {}
_cache_lock = Lock()


def vider_cache() -> None:
    with _cache_lock:
        _cache.clear()


def _cle_cache(demande: DemandeGeocodage) -> tuple:
    return tuple((valeur or "").strip().lower() for valeur in (demande.adresse, demande.commune, demande.code_postal))


def _nombre(texte: str | None) -> float | None:
    try:
        valeur = float(texte) if texte not in (None, "") else None
    except ValueError:
        return None
    return valeur if valeur is not None and math.isfinite(valeur) else None


def interpreter_reponse_csv(texte: str) -> dict[str, ResultatGeocodage]:
    """Résultat par valeur de la colonne « cle » ; lève GeocodageIndisponibleError si la réponse est inexploitable."""
    premiere = texte.split("\n", 1)[0]
    separateur = max((",", ";", "\t"), key=premiere.count)
    lecteur = csv.DictReader(io.StringIO(texte, newline=""), delimiter=separateur)
    if not lecteur.fieldnames or not {"cle", "latitude", "longitude", "result_status"} <= set(lecteur.fieldnames):
        raise GeocodageIndisponibleError("réponse du géocodage inexploitable (colonnes attendues absentes)")
    resultats = {}
    for ligne in lecteur:
        latitude, longitude = _nombre(ligne.get("latitude")), _nombre(ligne.get("longitude"))
        trouve = (ligne.get("result_status") == "ok" and latitude is not None and longitude is not None
                  and -90 <= latitude <= 90 and -180 <= longitude <= 180)
        score = _nombre(ligne.get("result_score"))
        resultats[ligne.get("cle") or ""] = ResultatGeocodage(
            trouve=trouve,
            latitude=latitude if trouve else None,
            longitude=longitude if trouve else None,
            score=min(1.0, max(0.0, score)) if trouve and score is not None else None,
            libelle=(ligne.get("result_label") or None) if trouve else None,
            type_resultat=(ligne.get("result_type") or None) if trouve else None,
            commune=(ligne.get("result_city") or None) if trouve else None,
        )
    return resultats


class GeocodageGeoplateforme(IGeocodageService):
    def __init__(self, url: str | None = None, timeout_s: float | None = None):
        self.url = (url or settings.geocodage_url).rstrip("/") + "/search/csv"
        self.timeout_s = timeout_s or settings.geocodage_timeout_s

    def geocoder(self, demandes: Sequence[DemandeGeocodage]) -> dict[str, ResultatGeocodage]:
        resultats: dict[str, ResultatGeocodage] = {}
        a_demander: list[DemandeGeocodage] = []
        maintenant = time.monotonic()
        with _cache_lock:
            for demande in demandes:
                en_cache = _cache.get(_cle_cache(demande))
                if en_cache and en_cache[0] > maintenant:
                    resultats[demande.cle] = en_cache[1]
                else:
                    a_demander.append(demande)
        if a_demander:
            obtenus = self._appeler(a_demander)
            with _cache_lock:
                if len(_cache) + len(a_demander) > CACHE_MAX_ENTREES:
                    _cache.clear()
                for demande in a_demander:
                    resultat = obtenus.get(demande.cle, ResultatGeocodage(trouve=False))
                    _cache[_cle_cache(demande)] = (maintenant + CACHE_TTL_S, resultat)
                    resultats[demande.cle] = resultat
        return resultats

    def _appeler(self, demandes: Sequence[DemandeGeocodage]) -> dict[str, ResultatGeocodage]:
        tampon = io.StringIO()
        ecrivain = csv.writer(tampon, lineterminator="\n")
        ecrivain.writerow(("cle", "adresse", "commune", "code_postal"))
        ecrivain.writerows((d.cle, d.adresse or "", d.commune or "", d.code_postal or "") for d in demandes)
        champs = [("columns", "adresse"), ("columns", "commune"), ("postcode", "code_postal"),
                  ("indexes", "address")] + [("result_columns", colonne) for colonne in COLONNES_RESULTAT]
        debut = time.monotonic()
        try:
            reponse = requests.post(
                self.url, data=champs, files={"data": ("adresses.csv", tampon.getvalue().encode("utf-8"), "text/csv")},
                timeout=self.timeout_s, allow_redirects=False, headers={"Accept": "text/csv"},
            )
        except requests.RequestException as exc:
            raise GeocodageIndisponibleError(f"géocodage injoignable ({type(exc).__name__})") from exc
        if reponse.status_code != 200:
            raise GeocodageIndisponibleError(f"géocodage en erreur (HTTP {reponse.status_code})")
        if len(reponse.content) > TAILLE_MAX_REPONSE:
            raise GeocodageIndisponibleError("réponse du géocodage trop volumineuse")
        resultats = interpreter_reponse_csv(reponse.content.decode("utf-8-sig", errors="replace"))
        logger.info("Géocodage par lot : %s adresse(s), %s trouvée(s), %.1f s.", len(demandes),
                    sum(1 for r in resultats.values() if r.trouve), time.monotonic() - debut)
        return resultats
