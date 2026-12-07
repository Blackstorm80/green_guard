"""Objets de sortie du rapport d'impact et du bulletin mensuel (domain/logic/impact.py)."""
from datetime import date

from pydantic import BaseModel


class ChiffreDTO(BaseModel):
    """Un chiffre du rapport, toujours accompagné de sa méthode et de son niveau de fiabilité
    (mesure, calcul, declaratif, estimation)."""
    valeur: float | None = None   # null : non calculable (surface inconnue…)
    unite: str
    methode: str
    fiabilite: str


class CorrectionClimatDTO(BaseModel):
    # Rapports au besoin : jours ayant un bilan FAO-56 des espaces de surface connue (même périmètre que le taux
    # de couverture)
    rapport_reel_besoin: float | None = None        # eau versée ÷ besoin théorique (indépendant du climat)
    rapport_reference_besoin: float | None = None   # volume de référence ÷ besoin théorique
    economie_pct: float | None = None               # 1 − réel comparé ÷ référence, en %
    methode: str
    fiabilite: str
    climat_neutralise: bool   # true seulement pour une référence estimée (qui suit le besoin de la période)


class ParametresImpactDTO(BaseModel):
    prix_m3_eur: float
    reference_arrosage: dict | None = None   # {type: mm_semaine | volume_annuel_m3, valeur}
    saison: dict                             # {mois_debut, mois_fin}


class ImpactEspaceDTO(BaseModel):
    """Détail d'un espace : valeurs brutes, sans méthode ni fiabilité répétées. Chaque champ suit la méthode et la
    fiabilité du chiffre de même nom de la synthèse (besoin_m3 → besoin_theorique, volume_reel_m3 → volume_reel,
    taux_couverture_pct → taux_couverture…). null : non calculable (surface inconnue, aucun bilan FAO-56)."""
    espace_id: int
    nom: str
    surface_m2: float | None = None
    source_eau: str
    jours_avec_bilan: int
    arrosages: int
    besoin_mm: float | None = None   # null : aucun bilan FAO-56 sur la période (besoin inconnu, pas nul)
    besoin_m3: float | None = None
    volume_recommande_m3: float | None = None
    volume_reel_m3: float
    volume_reel_jours_bilan_m3: float   # eau versée les seuls jours ayant un bilan FAO-56 (taux de couverture)
    volume_reference_m3: float | None = None
    economies_m3: float | None = None
    economies_eur: float | None = None
    taux_couverture_pct: float | None = None
    energie_rafraichissement_kwh: float | None = None
    carbone_kg_co2: float
    dernier_statut: str | None = None


class SyntheseImpactDTO(BaseModel):
    besoin_theorique: ChiffreDTO
    volume_recommande: ChiffreDTO
    volume_reel: ChiffreDTO
    volume_reference: ChiffreDTO
    volume_reel_compare: ChiffreDTO   # réel des espaces comparés : référence − réel comparé = économies
    economies_m3: ChiffreDTO
    economies_eur: ChiffreDTO
    volume_reel_jours_bilan: ChiffreDTO   # eau des jours ayant un bilan FAO-56 : numérateur du taux de couverture
    taux_couverture: ChiffreDTO
    correction_climat: CorrectionClimatDTO
    energie_rafraichissement: ChiffreDTO
    carbone: ChiffreDTO


class RapportImpactDTO(BaseModel):
    du: date
    au: date
    jours: int
    jours_en_saison: int
    parametres: ParametresImpactDTO
    reference_estimee: bool   # true : référence non renseignée, économies estimées
    synthese: SyntheseImpactDTO
    espaces: list[ImpactEspaceDTO]
    avertissements: list[str]


class ChiffreBulletinDTO(BaseModel):
    valeur: float | None = None
    unite: str
    mois_precedent: float | None = None
    variation_pct: float | None = None   # null si le mois précédent est nul ou inconnu
    methode: str
    fiabilite: str


class SanteBulletinDTO(ChiffreBulletinDTO):
    espaces_suivis: int                  # espaces ayant un bilan ce mois-ci
    pourcentage: float | None = None


class BulletinDTO(BaseModel):
    mois: str               # AAAA-MM
    libelle: str            # « juillet 2026 »
    du: date
    au: date
    mois_en_cours: bool     # chiffres arrêtés à aujourd'hui
    mois_precedent: str     # AAAA-MM du mois de comparaison
    precedent_du: date      # période comparée : le mois précédent entier, ou ses mêmes jours pour le mois en cours
    precedent_au: date
    eau_consommee: ChiffreBulletinDTO
    eau_economisee: ChiffreBulletinDTO
    euros_economises: ChiffreBulletinDTO
    espaces_bonne_sante: SanteBulletinDTO
    phrases: list[str]
    reference_estimee: bool
