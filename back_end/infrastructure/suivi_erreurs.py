"""Suivi des erreurs (Sentry ou GlitchTip, même protocole) : optionnel, activé seulement si SENTRY_DSN est défini.

Aucune donnée personnelle n'est envoyée :
- `send_default_pii=False` : ni cookies, ni adresse IP, ni utilisateur ;
- corps des requêtes jamais envoyés (`max_request_body_size="never"`), variables locales non capturées
  (elles peuvent contenir un e-mail, un nom ou un mot de passe en clair) ;
- journaux non transmis en fil d'Ariane (un message peut citer un e-mail) : seuls les journaux ERROR deviennent
  des événements ;
- en-têtes d'authentification, cookies, chaîne de requête et utilisateur retirés de chaque événement, et les
  secrets de la configuration (clé Open-Meteo, SECRET_KEY) masqués partout où ils apparaîtraient (URL d'un appel
  sortant dans un message d'exception, par exemple).
Aucune mesure de performance (traces) n'est envoyée.
"""
import logging

from config import settings

logger = logging.getLogger(__name__)

MASQUE = "[masqué]"
EN_TETES_SENSIBLES = {"authorization", "cookie", "set-cookie", "x-requested-with", "x-forwarded-for", "x-real-ip"}

_actif = False


def _secrets() -> list[str]:
    return [s for s in (settings.open_meteo_api_key, settings.secret_key) if s]


def masquer_secrets(valeur, secrets: list[str]):
    """Copie de `valeur` (dictionnaires, listes, textes imbriqués) où chaque secret est remplacé par un masque."""
    if isinstance(valeur, str):
        for secret in secrets:
            valeur = valeur.replace(secret, MASQUE)
        return valeur
    if isinstance(valeur, dict):
        return {cle: masquer_secrets(v, secrets) for cle, v in valeur.items()}
    if isinstance(valeur, list | tuple):
        return [masquer_secrets(v, secrets) for v in valeur]
    return valeur


def nettoyer_evenement(evenement: dict, _indice=None) -> dict:
    """`before_send` : retire ce qui pourrait identifier une personne ou exposer un secret."""
    evenement.pop("user", None)
    requete = evenement.get("request")
    if isinstance(requete, dict):
        for cle in ("cookies", "data", "query_string", "env"):
            requete.pop(cle, None)
        en_tetes = requete.get("headers")
        if isinstance(en_tetes, dict):
            requete["headers"] = {k: v for k, v in en_tetes.items() if k.lower() not in EN_TETES_SENSIBLES}
    return masquer_secrets(evenement, _secrets())


def nettoyer_fil_ariane(fil: dict, _indice=None) -> dict:
    """`before_breadcrumb` : un appel sortant (Open-Meteo avec clé) ne doit pas exposer le secret dans son URL."""
    return masquer_secrets(fil, _secrets())


def initialiser_suivi_erreurs(composant: str, version: str | None = None) -> bool:
    """À appeler une fois au démarrage du processus (API ou worker). Renvoie True si le suivi est actif."""
    global _actif
    if not settings.sentry_dsn:
        return False
    if _actif:
        return True
    import sentry_sdk
    from sentry_sdk.integrations.logging import LoggingIntegration

    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.environnement,
        release=f"greenguard@{version}" if version else None,
        server_name=composant,            # « api » ou « worker », jamais le nom de la machine
        send_default_pii=False,
        max_request_body_size="never",
        include_local_variables=False,
        traces_sample_rate=0.0,
        integrations=[LoggingIntegration(level=None, event_level=logging.ERROR)],
        before_send=nettoyer_evenement,
        before_breadcrumb=nettoyer_fil_ariane,
    )
    sentry_sdk.set_tag("composant", composant)
    _actif = True
    logger.info("Suivi des erreurs activé (%s, environnement %s).", composant, settings.environnement)
    return True
