"""Zones intelligentes : réglages de l'organisation, regroupement, noms et changements. Calculs purs.

Regroupement (`regrouper_espaces`) : classification hiérarchique à lien complet sur une distance qui combine
- la distance réelle entre deux espaces (km, haversine) ;
- une pénalité par critère choisi qui diffère (source d'eau, type de sol, exposition, besoin en eau).

Mode « auto » : le nombre de zones découle du rayon maximal. Avec le lien complet, deux espaces d'une même zone sont
au plus à 2 × rayon l'un de l'autre ; la pénalité d'un critère qui diffère vaut ce même seuil, si bien que deux
espaces séparés par un critère choisi ne sont jamais réunis (deux sources d'eau, deux arrêtés VigiEau possibles).
Mode « fixe » : exactement `nombre_zones` zones (au plus une par espace), même classification ; les critères y
pèsent comme une distance de 2 × rayon.

Noms (`nommer_groupes`) : quartier saisi le plus fréquent (champ « zone » de l'espace), sinon ville, sinon
« Zone N » ; doublons numérotés (« Lyon 2 »).
"""
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field

import numpy as np

from domain.logic.clustering import distance_km

CLE_PARAMETRES = "zones"

AUTO = "auto"
FIXE = "fixe"
MODES = (AUTO, FIXE)

SOURCE_EAU = "source_eau"
SOL = "sol"
EXPOSITION = "exposition"
BESOIN_EAU = "besoin_eau"
CRITERES = (SOURCE_EAU, SOL, EXPOSITION, BESOIN_EAU)

RAYON_MIN_KM, RAYON_MAX_KM = 0.2, 20.0
ZONES_MIN, ZONES_MAX = 1, 30


@dataclass(frozen=True)
class ReglagesZones:
    mode: str = AUTO
    rayon_max_km: float = 1.5          # mode auto : distance max entre un espace et le centre de sa zone (environ)
    nombre_zones: int = 5              # mode fixe
    criteres: tuple[str, ...] = (SOURCE_EAU,)
    recalcul_auto: bool = True         # à chaque ajout, modification, archivage ou restauration d'un espace
    notifier: bool = True              # notification aux gestionnaires quand les zones changent


def reglages_zones(parametres: dict | None) -> ReglagesZones:
    """Réglages stockés dans organisations.parametres["zones"] ; défauts pour toute valeur absente ou invalide."""
    brut = (parametres or {}).get(CLE_PARAMETRES) or {}
    defaut = ReglagesZones()
    mode = brut.get("mode") if brut.get("mode") in MODES else defaut.mode
    try:
        rayon = min(RAYON_MAX_KM, max(RAYON_MIN_KM, float(brut.get("rayon_max_km", defaut.rayon_max_km))))
    except (TypeError, ValueError):
        rayon = defaut.rayon_max_km
    try:
        nombre = min(ZONES_MAX, max(ZONES_MIN, int(brut.get("nombre_zones", defaut.nombre_zones))))
    except (TypeError, ValueError):
        nombre = defaut.nombre_zones
    criteres_bruts = brut.get("criteres", defaut.criteres)
    criteres = tuple(c for c in CRITERES if isinstance(criteres_bruts, list | tuple) and c in criteres_bruts)
    return ReglagesZones(mode=mode, rayon_max_km=rayon, nombre_zones=nombre, criteres=criteres,
                         recalcul_auto=bool(brut.get("recalcul_auto", defaut.recalcul_auto)),
                         notifier=bool(brut.get("notifier", defaut.notifier)))


def reglages_en_dict(reglages: ReglagesZones) -> dict:
    d = asdict(reglages)
    d["criteres"] = list(reglages.criteres)
    return d


# --- Regroupement --------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class EspaceAZoner:
    id: int
    latitude: float
    longitude: float
    ville: str | None = None
    quartier: str | None = None        # champ « zone » saisi sur l'espace
    source_eau: str | None = None
    type_sol: str | None = None
    exposition: str | None = None
    coefficient_cultural: float | None = None


@dataclass(frozen=True)
class GroupeZone:
    ids: list[int] = field(default_factory=list)
    centroid_lat: float = 0.0
    centroid_lon: float = 0.0
    rayon_km: float = 0.0


def classe_besoin_eau(coefficient: float | None) -> str | None:
    """Besoin en eau de la végétation (coefficient paysager) : faible, moyen ou fort."""
    if coefficient is None:
        return None
    if coefficient < 0.5:
        return "faible"
    return "moyen" if coefficient <= 0.8 else "fort"


def _valeur(espace: EspaceAZoner, critere: str) -> str | None:
    if critere == SOURCE_EAU:
        return espace.source_eau or "reseau"
    if critere == SOL:
        return (espace.type_sol or "").strip().lower() or None
    if critere == EXPOSITION:
        return (espace.exposition or "").strip().lower() or None
    return classe_besoin_eau(espace.coefficient_cultural)


def _matrice_distances(espaces: Sequence[EspaceAZoner], criteres: Sequence[str], penalite_km: float) -> np.ndarray:
    n = len(espaces)
    d = np.zeros((n, n))
    for i in range(n):
        for j in range(i + 1, n):
            a, b = espaces[i], espaces[j]
            valeur = distance_km(a.latitude, a.longitude, b.latitude, b.longitude)
            for critere in criteres:
                va, vb = _valeur(a, critere), _valeur(b, critere)
                # Valeur inconnue d'un côté : pas de pénalité (on ne sépare pas sur une donnée absente)
                if va is not None and vb is not None and va != vb:
                    valeur += penalite_km
            d[i, j] = d[j, i] = valeur
    return d


def regrouper_espaces(espaces: Sequence[EspaceAZoner], reglages: ReglagesZones) -> list[GroupeZone]:
    """Zones non vides, ordonnées du nord au sud puis d'ouest en est (noms stables d'un calcul à l'autre)."""
    if not espaces:
        return []
    seuil = 2 * reglages.rayon_max_km
    if len(espaces) == 1:
        etiquettes = [0]
    else:
        from sklearn.cluster import AgglomerativeClustering

        distances = _matrice_distances(espaces, reglages.criteres, penalite_km=seuil)
        if reglages.mode == FIXE:
            modele = AgglomerativeClustering(n_clusters=min(reglages.nombre_zones, len(espaces)),
                                             metric="precomputed", linkage="complete")
        else:
            # Seuil strict : une pénalité de critère (= seuil) ne fusionne jamais deux espaces
            modele = AgglomerativeClustering(n_clusters=None, distance_threshold=seuil - 1e-9,
                                             metric="precomputed", linkage="complete")
        etiquettes = modele.fit_predict(distances).tolist()

    groupes = []
    for etiquette in sorted(set(etiquettes)):
        membres = [e for e, l in zip(espaces, etiquettes, strict=True) if l == etiquette]
        lat = sum(e.latitude for e in membres) / len(membres)
        lon = sum(e.longitude for e in membres) / len(membres)
        rayon = max(distance_km(lat, lon, e.latitude, e.longitude) for e in membres)
        groupes.append(GroupeZone(ids=sorted(e.id for e in membres), centroid_lat=lat, centroid_lon=lon,
                                  rayon_km=round(rayon, 3)))
    return sorted(groupes, key=lambda g: (-round(g.centroid_lat, 4), round(g.centroid_lon, 4)))


def nommer_groupes(groupes: Sequence[GroupeZone], espaces: Sequence[EspaceAZoner]) -> list[str]:
    par_id = {e.id: e for e in espaces}
    bruts = []
    for index, groupe in enumerate(groupes):
        membres = [par_id[i] for i in groupe.ids if i in par_id]
        quartiers = Counter(q.strip() for e in membres if (q := e.quartier) and q.strip())
        villes = Counter(v.strip() for e in membres if (v := e.ville) and v.strip())
        if quartiers:
            nom = quartiers.most_common(1)[0][0]
            ville = villes.most_common(1)[0][0] if villes else None
            # « Lyon — 6e arrondissement » quand le quartier ne nomme pas déjà la ville
            if ville and ville.lower() not in nom.lower():
                nom = f"{ville} — {nom}"
        elif villes:
            nom = villes.most_common(1)[0][0]
        else:
            nom = f"Zone {index + 1}"
        bruts.append(nom)
    total = Counter(bruts)
    vus: Counter = Counter()
    noms = []
    for nom in bruts:
        vus[nom] += 1
        noms.append(nom if total[nom] == 1 else f"{nom} {vus[nom]}")
    return noms


# --- Changements ---------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class ChangementZones:
    zones_avant: int
    zones_apres: int
    espaces_deplaces: int        # espaces déjà zonés dont les voisins de zone ont changé

    @property
    def change(self) -> bool:
        return self.zones_avant != self.zones_apres or self.espaces_deplaces > 0

    def message(self, organisation: str | None = None) -> str:
        texte = f"Zones recalculées automatiquement : {self.zones_apres} zone(s)"
        if self.zones_avant != self.zones_apres:
            texte += f" (avant : {self.zones_avant})"
        texte += "."
        if self.espaces_deplaces:
            texte += f" {self.espaces_deplaces} espace(s) ont changé de zone."
        return texte


def comparer_partitions(avant: Sequence[Sequence[int]], apres: Sequence[Sequence[int]]) -> ChangementZones:
    """Un espace est « déplacé » si, parmi les espaces présents avant et après, ses compagnons de zone changent.

    Un espace ajouté ou archivé ne compte pas comme déplacé ; il ne déplace pas non plus les autres s'il rejoint ou
    quitte simplement une zone existante.
    """
    communs = set().union(*map(set, avant)) & set().union(*map(set, apres)) if avant and apres else set()
    zone_avant = {i: frozenset(g) & communs for g in avant for i in g if i in communs}
    zone_apres = {i: frozenset(g) & communs for g in apres for i in g if i in communs}
    deplaces = sum(1 for i in communs if zone_avant[i] != zone_apres[i])
    return ChangementZones(len([g for g in avant if g]), len([g for g in apres if g]), deplaces)
