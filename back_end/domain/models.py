from datetime import date

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    false,
    func,
    select,
    true,
)
from sqlalchemy.orm import column_property, relationship

from domain.logic.canicule import AUCUNE as SENSIBILITE_AUCUNE
from domain.logic.canicule import SENSIBILITES
from domain.logic.droits import LECTEUR, ROLES, permissions_du_role
from domain.logic.exploitation import SOURCE_MODELE, SOURCES_MESURE, STATUTS_PASSAGE
from domain.logic.fao56 import reserve_utile_de_l_espace
from domain.logic.plantations import EN_GARANTIE, STATUTS_PLANTATION, STATUTS_VIVANTS
from domain.logic.secheresse import INCONNU, NIVEAUX, RESEAU, SOURCES_EAU
from infrastructure.database import Base

STATUTS_HYDRIQUES = ("Optimal", "A surveiller", "Critique")
TYPES_INTERVENTION = ("arrosage", "ombrage", "taille", "fertilisation", "traitement", "nettoyage", "diagnostic")
STATUTS_INTERVENTION = ("planifiee", "en_cours", "terminee")


def _in(colonne: str, valeurs: tuple) -> str:
    return f"{colonne} IN ({', '.join(repr(v) for v in valeurs)})"


# Table d'association many-to-many ZoneIntelligente <-> EspaceVert
zone_espaces = Table(
    "zone_espaces",
    Base.metadata,
    Column("zone_id", Integer, ForeignKey("zones_intelligentes.id", ondelete="CASCADE"), primary_key=True),
    Column("espace_id", Integer, ForeignKey("espaces_verts.id", ondelete="CASCADE"), primary_key=True),
)


#  1. ORGANISATIONS & UTILISATEURS
class Organisation(Base):
    """Collectivité cliente : son patrimoine et ses membres sont cloisonnés (filtrage applicatif + RLS)."""
    __tablename__ = "organisations"

    id = Column(Integer, primary_key=True, index=True)
    nom = Column(String(120), nullable=False)
    slug = Column(String(80), nullable=False, unique=True, index=True)
    parametres = Column(JSON, nullable=True)  # paramètres métier propres à la collectivité
    cree_le = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    membres = relationship("User", back_populates="organisation", passive_deletes=True)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint(_in("role", ROLES), name="role"),)

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    organisation_id = Column(Integer, ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    role = Column(String, nullable=False, default=LECTEUR, server_default=LECTEUR)
    # Administrateur de la plateforme (crée les organisations), indépendant du rôle dans l'organisation
    est_superadmin = Column(Boolean, nullable=False, default=False, server_default=false())
    is_active = Column(Boolean, nullable=False, default=True, server_default=true())
    avatar_url = Column(String, nullable=True)
    # Point du matin par e-mail (préférence personnelle, désactivée par défaut) et jour du dernier envoi
    # (un seul envoi par jour, même si le worker redémarre après l'heure prévue)
    point_du_matin = Column(Boolean, nullable=False, default=False, server_default=false())
    point_du_matin_envoye_le = Column(Date, nullable=True)

    organisation = relationship("Organisation", back_populates="membres")
    notifications = relationship("Notification", back_populates="user", passive_deletes=True)

    @property
    def permissions(self) -> list[str]:
        return permissions_du_role(self.role)


# 2. BOTANIQUE & CATALOGUE
class Plante(Base):
    __tablename__ = "plantes"
    id = Column(Integer, primary_key=True, index=True)
    nom_scientifique = Column(String, index=True)
    nom_commun = Column(String)
    famille = Column(String)
    ph_ideal = Column(Float)
    besoin_eau = Column(String)
    url_image = Column(String, nullable=True)


class Auxiliaire(Base):
    __tablename__ = "auxiliaires"
    id = Column(Integer, primary_key=True, index=True)
    nom = Column(String, index=True)
    description = Column(Text)
    role = Column(String)
    url_image = Column(String, nullable=True)


class EspeceVegetale(Base):
    __tablename__ = "especes_vegetales"
    id = Column(Integer, primary_key=True, index=True)
    nom_scientifique = Column(String, index=True)
    nom_commun = Column(String, nullable=True)
    famille = Column(String, nullable=True)
    temperature_min = Column(Float, nullable=True)
    temperature_max = Column(Float, nullable=True)
    humidite_min = Column(Float, nullable=True)
    humidite_max = Column(Float, nullable=True)


class TypeAlerte(Base):
    __tablename__ = "types_alertes"
    id = Column(Integer, primary_key=True, index=True)
    code = Column(String, unique=True, index=True)
    libelle = Column(String)

    alertes = relationship("Alerte", back_populates="type_alerte")


class NiveauAlerte(Base):
    __tablename__ = "niveaux_alertes"
    id = Column(Integer, primary_key=True, index=True)
    code = Column(String, unique=True, index=True)
    libelle = Column(String)
    priorite = Column(Integer, default=0)

    alertes = relationship("Alerte", back_populates="niveau_alerte")


class Alerte(Base):
    __tablename__ = "alertes"
    id = Column(Integer, primary_key=True, index=True)
    espace_id = Column(Integer, ForeignKey("espaces_verts.id", ondelete="CASCADE"), nullable=True, index=True)
    type_alerte_id = Column(Integer, ForeignKey("types_alertes.id"), nullable=True)
    niveau_alerte_id = Column(Integer, ForeignKey("niveaux_alertes.id"), nullable=True)
    message = Column(Text)
    est_resolue = Column(Boolean, default=False)
    cree_le = Column(DateTime(timezone=True), server_default=func.now())

    type_alerte = relationship("TypeAlerte", back_populates="alertes")
    niveau_alerte = relationship("NiveauAlerte", back_populates="alertes")


#  3. ESPACES & LOGIQUE MÉTIER
class EspaceVert(Base):
    __tablename__ = "espaces_verts"
    __table_args__ = (
        CheckConstraint(_in("source_eau", SOURCES_EAU), name="source_eau"),
        CheckConstraint(_in("sensibilite", SENSIBILITES), name="sensibilite"),
        CheckConstraint("geocodage_score IS NULL OR (geocodage_score >= 0 AND geocodage_score <= 1)",
                        name="geocodage_score"),
    )

    id = Column(Integer, primary_key=True, index=True)
    nom = Column(String, nullable=False)
    ville = Column(String, nullable=True)
    # Adresse postale (facultative, renseignée surtout par l'import du patrimoine)
    adresse = Column(String(200), nullable=True)
    code_postal = Column(String(10), nullable=True)
    # Confiance de la position trouvée par géocodage de l'adresse (score BAN de 0 à 1) ; NULL : position saisie
    # (ou lue dans le fichier importé). Remise à NULL quand la position est corrigée à la main.
    geocodage_score = Column(Float, nullable=True)
    zone = Column(String, nullable=True)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    surface_m2 = Column(Float, nullable=True)
    type_espace = Column(String, nullable=False, default="Jardin", server_default="Jardin")
    type_sol = Column(String, nullable=True)
    ph_actuel = Column(Float, nullable=True)
    exposition = Column(String, nullable=True)
    drainage = Column(String, nullable=True)
    humidite_cible = Column(Float, nullable=True)
    frequence_arrosage_auto = Column(Integer, nullable=True)
    profondeur_racinaire = Column(Float, nullable=True)
    type_irrigation = Column(String, nullable=True)
    # Débit de l'arrosage (L/min) : convertit la dose recommandée en minutes
    debit_arrosage_l_min = Column(Float, nullable=True)
    date_derniere_fertilisation = Column(Date, nullable=True)
    sante_percent = Column(Float, nullable=True)
    # Surcharge facultative de la réserve utile (mm) ; NULL : réserve calculée (TAW FAO-56, sol × racines)
    reserve_utile_max = Column(Float, nullable=True)
    # Coefficient paysager KL (0,8 : gazon de saison fraîche)
    coefficient_cultural = Column(Float, nullable=False, default=0.8, server_default="0.8")
    # Mode sécheresse : ressource prélevée (zone d'alerte VigiEau) et âge de la plantation (dérogation)
    source_eau = Column(String(20), nullable=False, default=RESEAU, server_default=RESEAU)
    date_plantation = Column(Date, nullable=True)
    # Public sensible à la chaleur qui fréquente l'espace (priorités canicule) : école, crèche, EHPAD…
    sensibilite = Column(String(20), nullable=False, default=SENSIBILITE_AUCUNE, server_default=SENSIBILITE_AUCUNE)
    cree_le = Column(DateTime(timezone=True), server_default=func.now())
    # Archivage (au lieu de la suppression) : NULL = espace actif. Un espace archivé sort des listes et des
    # calculs mais garde son historique (mesures, bilans, arrosages, registre sécheresse).
    archive_le = Column(DateTime(timezone=True), nullable=True)

    organisation_id = Column(Integer, ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    # Historique seulement : l'espace appartient à l'organisation, pas à son créateur
    cree_par = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    mesures = relationship("Mesure", back_populates="espace", cascade="all, delete-orphan", passive_deletes=True)
    bilans_hydriques = relationship("BilanHydriqueJournalier", back_populates="espace", passive_deletes=True)
    capteurs = relationship("Capteur", back_populates="espace", passive_deletes=True)
    interventions = relationship("Intervention", back_populates="espace", passive_deletes=True)
    restrictions_secheresse = relationship("RestrictionSecheresse", back_populates="espace", passive_deletes=True)
    plantations = relationship("Plantation", back_populates="espace", passive_deletes=True)
    zones = relationship("ZoneIntelligente", secondary=zone_espaces, back_populates="espaces")

    @property
    def zone_id(self) -> int | None:
        """Zone intelligente de rattachement (le clustering affecte une seule zone par espace)."""
        return self.zones[0].id if self.zones else None

    @property
    def reserve_utile_effective_mm(self) -> float:
        """Réserve utile totale utilisée par le bilan : la surcharge si elle est saisie, sinon la TAW calculée."""
        return reserve_utile_de_l_espace(self)


class Plantation(Base):
    """Plantation suivie pendant sa garantie de reprise (domain/logic/plantations.py)."""
    __tablename__ = "plantations"
    __table_args__ = (
        CheckConstraint(_in("statut", STATUTS_PLANTATION), name="statut"),
        CheckConstraint("nombre > 0", name="nombre_positif"),
        CheckConstraint("fin_garantie >= date_plantation", name="fin_garantie"),
    )

    id = Column(Integer, primary_key=True, index=True)
    espace_id = Column(Integer, ForeignKey("espaces_verts.id", ondelete="CASCADE"), nullable=False, index=True)
    espece_libelle = Column(String(200), nullable=False)
    nombre = Column(Integer, nullable=False, default=1, server_default="1")
    date_plantation = Column(Date, nullable=False)
    fin_garantie = Column(Date, nullable=False)
    statut = Column(String(20), nullable=False, default=EN_GARANTIE, server_default=EN_GARANTIE)
    notes = Column(Text, nullable=True)
    cree_le = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    cree_par = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    espace = relationship("EspaceVert", back_populates="plantations")

    @property
    def espace_nom(self) -> str:
        return self.espace.nom


# Filtre des espaces actifs (non archivés) : listes, calculs, worker
ESPACE_ACTIF = EspaceVert.archive_le.is_(None)


# Plantation encore en place la plus récente : dérogation « jeunes plantations » d'un espace sans date propre
EspaceVert.date_derniere_plantation = column_property(
    select(func.max(Plantation.date_plantation))
    .where(Plantation.espace_id == EspaceVert.id, Plantation.statut.in_(STATUTS_VIVANTS))
    .correlate_except(Plantation)
    .scalar_subquery(),
    deferred=False,
)


class ZoneIntelligente(Base):
    __tablename__ = "zones_intelligentes"
    id = Column(Integer, primary_key=True, index=True)
    nom = Column(String, nullable=False)
    organisation_id = Column(Integer, ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True)
    description = Column(Text, nullable=True)
    granularite = Column(String, nullable=True)
    centroid_lat = Column(Float, nullable=True)
    centroid_lon = Column(Float, nullable=True)
    rayon_km = Column(Float, nullable=True)
    sante_moyenne = Column(Float, nullable=True)
    nb_espaces = Column(Integer, nullable=False, default=0, server_default="0")

    espaces = relationship("EspaceVert", secondary=zone_espaces, back_populates="zones")


class ClusteringConfig(Base):
    """Paramètres de clustering ; organisation_id NULL = configuration par défaut de l'instance."""
    __tablename__ = "clustering_configs"
    id = Column(Integer, primary_key=True, index=True)
    nom_config = Column(String, unique=True)
    organisation_id = Column(Integer, ForeignKey("organisations.id", ondelete="CASCADE"), nullable=True, index=True)
    n_clusters = Column(Integer, nullable=False, default=5, server_default="5")
    distance_max = Column(Float, default=0.5)
    algorithme = Column(String, default="KMEANS")
    granularite = Column(String, nullable=True)
    rayon_max_km = Column(Float, nullable=True)


#  4. CAPTEURS & MESURES
class Capteur(Base):
    __tablename__ = "capteurs"
    id = Column(Integer, primary_key=True, index=True)
    nom = Column(String)
    type = Column(String)
    emplacement = Column(String, nullable=True)
    espace_id = Column(Integer, ForeignKey("espaces_verts.id", ondelete="CASCADE"), nullable=False, index=True)
    est_actif = Column(Boolean, default=True)

    espace = relationship("EspaceVert", back_populates="capteurs")


class Mesure(Base):
    """Relevé d'un espace : « modele » (une ligne par espace et par jour, mise à jour à chaque passage du job)
    ou « capteur » (capteur de terrain, préférée tant qu'elle a moins de 6 h)."""
    __tablename__ = "mesures"
    __table_args__ = (
        Index("ix_mesures_espace_timestamp", "espace_id", "timestamp"),
        CheckConstraint(_in("source", SOURCES_MESURE), name="source"),
    )

    id = Column(Integer, primary_key=True, index=True)
    espace_id = Column(Integer, ForeignKey("espaces_verts.id", ondelete="CASCADE"), nullable=False)
    temperature = Column(Float)
    humidite_sol = Column(Float)
    humidite_air = Column(Float)
    co2 = Column(Float, nullable=True)
    timestamp = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    source = Column(String(20), nullable=False, default=SOURCE_MODELE, server_default=SOURCE_MODELE)

    espace = relationship("EspaceVert", back_populates="mesures")


# 5. ANALYSE & NOTIFICATIONS
class BilanHydriqueJournalier(Base):
    __tablename__ = "bilans_hydriques"
    __table_args__ = (
        UniqueConstraint("espace_id", "date", name="uq_bilans_hydriques_espace_date"),
        CheckConstraint(_in("statut_hydrique", STATUTS_HYDRIQUES), name="statut"),
    )

    id = Column(Integer, primary_key=True, index=True)
    espace_id = Column(Integer, ForeignKey("espaces_verts.id", ondelete="CASCADE"), nullable=False, index=True)
    # Callable : évalué à chaque insertion (et non une seule fois à l'import du module)
    date = Column(Date, nullable=False, default=date.today)
    reserve_utile_fin_journee = Column(Float, nullable=False)  # TAW − épuisement de fin de journée
    indice_stress = Column(Float, nullable=False, default=0.0)  # épuisement / TAW
    statut_hydrique = Column(String, nullable=False, default="Optimal")
    stress_sanitaire = Column(Float, nullable=True)

    # Termes conservés du bilan FAO-56 (mm, sauf coefficients) : NULL pour les bilans antérieurs au modèle
    et0_mm = Column(Float, nullable=True)
    kl = Column(Float, nullable=True)
    ks = Column(Float, nullable=True)
    etc_mm = Column(Float, nullable=True)
    pluie_mm = Column(Float, nullable=True)
    pluie_efficace_mm = Column(Float, nullable=True)
    arrosage_mm = Column(Float, nullable=True)
    drainage_mm = Column(Float, nullable=True)
    epuisement_debut_mm = Column(Float, nullable=True)
    epuisement_fin_mm = Column(Float, nullable=True)
    taw_mm = Column(Float, nullable=True)
    raw_mm = Column(Float, nullable=True)
    version_modele = Column(String(40), nullable=False)  # ex. fao56-paysager-1 ; historique-v1 avant
    source_meteo = Column(String(40), nullable=True)

    espace = relationship("EspaceVert", back_populates="bilans_hydriques")


class RestrictionSecheresse(Base):
    """Niveau VigiEau en vigueur au point de l'espace, un relevé par jour (fuseau métier)."""
    __tablename__ = "restrictions_secheresse"
    __table_args__ = (
        UniqueConstraint("espace_id", "date", name="uq_restrictions_secheresse_espace_date"),
        CheckConstraint(_in("niveau", NIVEAUX), name="niveau"),
    )

    id = Column(Integer, primary_key=True, index=True)
    espace_id = Column(Integer, ForeignKey("espaces_verts.id", ondelete="CASCADE"), nullable=False, index=True)
    date = Column(Date, nullable=False)
    niveau = Column(String(20), nullable=False)   # « aucune » : aucune zone d'alerte en vigueur
    type_zone = Column(String(3), nullable=True)  # AEP, SOU ou SUP
    zone_nom = Column(String(255), nullable=True)
    zone_code = Column(String(60), nullable=True)
    arrete_identifiant = Column(String(40), nullable=True)
    arrete_url = Column(String(500), nullable=True)
    recupere_le = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    espace = relationship("EspaceVert", back_populates="restrictions_secheresse")


class Notification(Base):
    __tablename__ = "notifications"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    message = Column(String, nullable=False)
    type = Column(String, nullable=False, default="info", server_default="info")
    # Espace concerné (alertes du worker) : une alerte par espace et par jour ; conservée si l'espace disparaît
    espace_id = Column(Integer, ForeignKey("espaces_verts.id", ondelete="SET NULL"), nullable=True, index=True)
    est_lue = Column(Boolean, nullable=False, default=False, server_default=false())
    cree_le = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    # « Reporter 24 h » : masquée jusqu'à cet instant (les alertes du même espace émises entre-temps aussi)
    reporte_jusqu_au = Column(DateTime(timezone=True), nullable=True)

    user = relationship("User", back_populates="notifications")
    espace = relationship("EspaceVert", viewonly=True)


class ActionIrrigation(Base):
    """Eau apportée, comptée dans le bilan du jour de son horodatage (fuseau métier)."""
    __tablename__ = "actions_irrigation"
    id = Column(Integer, primary_key=True, index=True)
    espace_id = Column(Integer, ForeignKey("espaces_verts.id", ondelete="CASCADE"), nullable=False, index=True)
    quantite_mm = Column(Float, nullable=False)
    timestamp = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    # Intervention d'arrosage terminée à l'origine de l'apport (unique : jamais comptée deux fois)
    intervention_id = Column(Integer, ForeignKey("interventions.id", ondelete="CASCADE"), nullable=True,
                             unique=True)


class Intervention(Base):
    """Action terrain sur un espace (arrosage, ombrage, taille…)."""
    __tablename__ = "interventions"
    __table_args__ = (
        CheckConstraint(_in("type", TYPES_INTERVENTION), name="type"),
        CheckConstraint(_in("statut", STATUTS_INTERVENTION), name="statut"),
        CheckConstraint(_in("secheresse_niveau", (*NIVEAUX, INCONNU)), name="secheresse_niveau"),
    )

    id = Column(Integer, primary_key=True, index=True)
    espace_id = Column(Integer, ForeignKey("espaces_verts.id", ondelete="CASCADE"), nullable=False, index=True)
    type = Column(String(30), nullable=False)
    description = Column(String(500), nullable=True)
    volume_eau_l = Column(Float, nullable=True)
    statut = Column(String(20), nullable=False, default="planifiee", server_default="planifiee")
    planifiee_le = Column(DateTime(timezone=True), nullable=True)
    realisee_le = Column(DateTime(timezone=True), nullable=True)
    cree_le = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    cree_par = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    # Registre sécheresse d'un arrosage, figé à sa réalisation : agent, niveau VigiEau, plage interdite
    # (« 11:00–18:00 »), dérogation retenue et zone d'alerte. NULL avant le registre ou hors arrosage.
    realisee_par = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    secheresse_niveau = Column(String(20), nullable=True)
    secheresse_plage_interdite = Column(String(20), nullable=True)
    secheresse_derogation = Column(String(200), nullable=True)
    secheresse_zone = Column(String(255), nullable=True)

    espace = relationship("EspaceVert", back_populates="interventions")
    action_irrigation = relationship("ActionIrrigation", uselist=False, viewonly=True)

    @property
    def arrosage_compte_mm(self) -> float | None:
        """Hauteur d'eau comptée dans le bilan pour cet arrosage (None : rien de compté)."""
        return self.action_irrigation.quantite_mm if self.action_irrigation else None

    @property
    def avertissement_secheresse(self) -> str | None:
        """Arrosage réalisé sans niveau VigiEau connu : non bloqué, mais signalé."""
        if self.secheresse_niveau == INCONNU:
            return ("Niveau VigiEau indisponible au moment de l'arrosage : vérifiez qu'il respectait l'arrêté "
                    "sécheresse en vigueur.")
        return None


# 6. EXPLOITATION
class TravailPlanifie(Base):
    """Signal de vie d'une tâche planifiée (une ligne par tâche, mise à jour à chaque passage du worker).

    Table de l'instance, sans organisation : les compteurs portent sur toutes les organisations.
    """
    __tablename__ = "travaux_planifies"
    __table_args__ = (CheckConstraint(_in("dernier_statut", STATUTS_PASSAGE), name="dernier_statut"),)

    nom = Column(String(80), primary_key=True)
    dernier_debut = Column(DateTime(timezone=True), nullable=True)
    derniere_fin = Column(DateTime(timezone=True), nullable=True)
    dernier_statut = Column(String(20), nullable=True)
    espaces_traites = Column(Integer, nullable=False, default=0, server_default="0")
    espaces_ignores = Column(Integer, nullable=False, default=0, server_default="0")
    message = Column(String(500), nullable=True)
