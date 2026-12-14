"""Configuration centralisée (ADR-8) : seul module qui lit les variables d'environnement."""
import os
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import load_dotenv

load_dotenv()

LONGUEUR_MIN_SECRET = 32
SECURITES_SMTP = ("starttls", "ssl", "aucune")
ENVIRONNEMENTS = ("production", "developpement", "test")


def _bool(nom: str, defaut: bool) -> bool:
    return os.getenv(nom, str(defaut)).strip().lower() in ("1", "true", "yes", "oui")


def _obligatoire(nom: str, exemple: str) -> str:
    valeur = os.getenv(nom)
    if not valeur:
        raise RuntimeError(f"Variable d'environnement {nom} manquante. Exemple : {exemple}")
    return valeur


@dataclass(frozen=True)
class Settings:
    database_url: str = field(default_factory=lambda: _obligatoire(
        "DATABASE_URL", "postgresql://greenguard:secret@localhost:5432/greenguard"))
    secret_key: str = field(default_factory=lambda: _obligatoire(
        "SECRET_KEY", 'python -c "import secrets; print(secrets.token_hex(32))"'))
    frontend_url: str | None = field(default_factory=lambda: os.getenv("FRONTEND_URL"))

    # Session : jeton JWT transporté dans un cookie httpOnly (ADR-6)
    access_token_minutes: int = field(default_factory=lambda: int(os.getenv("ACCESS_TOKEN_MINUTES", "60")))
    cookie_name: str = "gg_session"
    # Secure par défaut ; ne le désactiver que pour une pile locale servie en HTTP hors localhost
    cookie_secure: bool = field(default_factory=lambda: _bool("COOKIE_SECURE", True))

    # Limitation de débit de l'authentification. Connexion : quota strict par identifiant (bourrage
    # d'identifiants) et quota large par IP (une collectivité entière peut partager une IP de sortie).
    # Inscription : quota strict par IP.
    auth_rate_limit: int = field(default_factory=lambda: int(os.getenv("AUTH_RATE_LIMIT", "10")))
    auth_rate_limit_ip: int = field(default_factory=lambda: int(os.getenv("AUTH_RATE_LIMIT_IP", "100")))
    auth_rate_window_s: int = field(default_factory=lambda: int(os.getenv("AUTH_RATE_WINDOW_S", "60")))
    # Proxys dont les en-têtes X-Forwarded-* sont crus : transmis à uvicorn (--forwarded-allow-ips,
    # CMD du Dockerfile) ; sans cela, toutes les requêtes semblent venir de l'adresse du proxy.
    trusted_proxies: str = field(default_factory=lambda: os.getenv("TRUSTED_PROXIES", "127.0.0.1"))

    # Documentation interactive (/docs, /redoc, /openapi.json) : fermée par défaut (production)
    enable_docs: bool = field(default_factory=lambda: _bool("ENABLE_DOCS", False))

    # Fuseau du « jour » métier : celui de la météo journalière et du bilan hydrique
    fuseau_horaire: str = field(default_factory=lambda: os.getenv("FUSEAU_HORAIRE", "Europe/Paris"))

    # Mode sécheresse : API publique VigiEau (sans clé). URL fixée par l'exploitant, jamais par un utilisateur.
    vigieau_url: str = field(default_factory=lambda: os.getenv("VIGIEAU_URL", "https://api.vigieau.gouv.fr/api/zones"))
    vigieau_timeout_s: float = field(default_factory=lambda: float(os.getenv("VIGIEAU_TIMEOUT_S", "10")))

    # Import du patrimoine : géocodage des adresses par la Géoplateforme de l'IGN (Base Adresse Nationale, sans clé).
    # URL fixée par l'exploitant ; le géocodage par lot est appelé sur {GEOCODAGE_URL}/search/csv.
    geocodage_url: str = field(default_factory=lambda: os.getenv("GEOCODAGE_URL", "https://data.geopf.fr/geocodage"))
    geocodage_timeout_s: float = field(default_factory=lambda: float(os.getenv("GEOCODAGE_TIMEOUT_S", "30")))

    # Envoi d'e-mails (point du matin) : sans SMTP_HOST, les messages sont seulement journalisés, jamais en échec.
    # SMTP_SECURITE : starttls (port 587), ssl (port 465) ou aucune (relais local, Mailpit en développement).
    smtp_host: str | None = field(default_factory=lambda: os.getenv("SMTP_HOST") or None)
    smtp_port: int = field(default_factory=lambda: int(os.getenv("SMTP_PORT", "587")))
    smtp_securite: str = field(default_factory=lambda: os.getenv("SMTP_SECURITE", "starttls").strip().lower())
    smtp_utilisateur: str | None = field(default_factory=lambda: os.getenv("SMTP_UTILISATEUR") or None)
    smtp_mot_de_passe: str | None = field(default_factory=lambda: os.getenv("SMTP_MOT_DE_PASSE") or None)
    smtp_expediteur: str = field(default_factory=lambda: os.getenv(
        "SMTP_EXPEDITEUR", "GreenGuard <ne-pas-repondre@localhost>"))
    smtp_timeout_s: float = field(default_factory=lambda: float(os.getenv("SMTP_TIMEOUT_S", "10")))
    # Adresse de l'application vue par les destinataires (liens des e-mails) ; défaut : FRONTEND_URL
    app_url: str | None = field(default_factory=lambda: os.getenv("APP_URL") or os.getenv("FRONTEND_URL") or None)
    # Heure d'envoi du point du matin (fuseau du jour métier, FUSEAU_HORAIRE)
    point_du_matin_heure: int = field(default_factory=lambda: int(os.getenv("POINT_DU_MATIN_HEURE", "7")))

    # Job planifié : à n'activer que dans UN processus (service worker en production)
    enable_scheduler: bool = field(default_factory=lambda: _bool("ENABLE_SCHEDULER", False))

    # Pool de connexions : à dimensionner avec le nombre de threads du serveur (40 par défaut)
    db_pool_size: int = field(default_factory=lambda: int(os.getenv("DB_POOL_SIZE", "10")))
    db_max_overflow: int = field(default_factory=lambda: int(os.getenv("DB_MAX_OVERFLOW", "20")))
    db_pool_timeout_s: int = field(default_factory=lambda: int(os.getenv("DB_POOL_TIMEOUT_S", "10")))

    # Environnement d'exécution : « production » (défaut, prudent), « developpement » ou « test ».
    # Sert l'avertissement de licence météo au démarrage et l'environnement du suivi des erreurs.
    environnement: str = field(default_factory=lambda: os.getenv("ENVIRONNEMENT", "production").strip().lower())

    # Open-Meteo : sans clé, point d'accès gratuit réservé à un usage NON commercial ; avec la clé d'une offre
    # commerciale, point d'accès client (customer-api.open-meteo.com, paramètre apikey). Jamais journalisée.
    open_meteo_api_key: str | None = field(default_factory=lambda: os.getenv("OPEN_METEO_API_KEY") or None)

    # Suivi des erreurs (Sentry ou GlitchTip, protocole Sentry) : désactivé sans DSN
    sentry_dsn: str | None = field(default_factory=lambda: os.getenv("SENTRY_DSN") or None)

    log_level: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO"))
    log_format: str = field(default_factory=lambda: os.getenv("LOG_FORMAT", "text"))  # "text" | "json"
    hsts: bool = field(default_factory=lambda: _bool("HSTS", False))  # à activer derrière HTTPS

    def __post_init__(self):
        # RFC 7518 §3.2 : une clé HS256 doit faire au moins 256 bits
        if len(self.secret_key) < LONGUEUR_MIN_SECRET:
            raise RuntimeError(
                f"SECRET_KEY trop courte ({len(self.secret_key)} caractères, minimum {LONGUEUR_MIN_SECRET}). "
                'Générer : python -c "import secrets; print(secrets.token_hex(32))"'
            )
        if not self.vigieau_url.startswith("https://"):
            raise RuntimeError(f"VIGIEAU_URL doit être une URL https ({self.vigieau_url!r}).")
        if not 0 < self.vigieau_timeout_s <= 60:
            raise RuntimeError(f"VIGIEAU_TIMEOUT_S hors bornes ({self.vigieau_timeout_s}, attendu entre 0 et 60 s).")
        if not self.geocodage_url.startswith("https://"):
            raise RuntimeError(f"GEOCODAGE_URL doit être une URL https ({self.geocodage_url!r}).")
        if not 0 < self.geocodage_timeout_s <= 120:
            raise RuntimeError(
                f"GEOCODAGE_TIMEOUT_S hors bornes ({self.geocodage_timeout_s}, attendu entre 0 et 120 s).")
        if self.smtp_securite not in SECURITES_SMTP:
            raise RuntimeError(f"SMTP_SECURITE invalide ({self.smtp_securite!r}) : {', '.join(SECURITES_SMTP)}.")
        if not 0 < self.smtp_port < 65536:
            raise RuntimeError(f"SMTP_PORT hors bornes ({self.smtp_port}).")
        if not 0 < self.smtp_timeout_s <= 60:
            raise RuntimeError(f"SMTP_TIMEOUT_S hors bornes ({self.smtp_timeout_s}, attendu entre 0 et 60 s).")
        if self.app_url is not None and not self.app_url.startswith(("https://", "http://")):
            raise RuntimeError(f"APP_URL doit être une URL http(s) ({self.app_url!r}).")
        if not 0 <= self.point_du_matin_heure <= 23:
            raise RuntimeError(f"POINT_DU_MATIN_HEURE hors bornes ({self.point_du_matin_heure}, attendu de 0 à 23).")
        if self.environnement not in ENVIRONNEMENTS:
            raise RuntimeError(
                f"ENVIRONNEMENT invalide ({self.environnement!r}, attendu : {', '.join(ENVIRONNEMENTS)}).")
        if self.sentry_dsn and not self.sentry_dsn.startswith(("https://", "http://")):
            raise RuntimeError("SENTRY_DSN doit être une URL (https://<clé>@<hôte>/<projet>).")
        try:
            ZoneInfo(self.fuseau_horaire)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise RuntimeError(
                f"FUSEAU_HORAIRE invalide ({self.fuseau_horaire!r}). Exemple : Europe/Paris"
            ) from exc

    @property
    def en_production(self) -> bool:
        return self.environnement == "production"

    @property
    def fuseau(self) -> ZoneInfo:
        return ZoneInfo(self.fuseau_horaire)

    @property
    def allowed_origins(self) -> list[str]:
        origines = ["http://localhost:3000", "http://localhost:5173"]
        if self.frontend_url and self.frontend_url not in origines:
            origines.append(self.frontend_url)
        return origines


settings = Settings()
