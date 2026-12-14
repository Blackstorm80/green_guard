"""Envoi d'e-mails par SMTP (smtplib) : STARTTLS, SSL implicite ou relais local sans chiffrement (Mailpit).

Configuration (config.py) : SMTP_HOST, SMTP_PORT, SMTP_SECURITE, SMTP_UTILISATEUR, SMTP_MOT_DE_PASSE,
SMTP_EXPEDITEUR, SMTP_TIMEOUT_S. Serveur fixé par l'exploitant, jamais par un utilisateur (pas de SSRF).

Sans SMTP_HOST : rien n'est envoyé, le destinataire et le sujet sont journalisés (INFO), le corps du message en
DEBUG seulement (LOG_LEVEL=DEBUG en développement pour lire un lien). Un échec d'envoi (serveur injoignable,
authentification refusée…) est journalisé et renvoie False : il n'interrompt jamais l'appelant.
Service partagé : point du matin (lot front), e-mails du compte (lot confiance).
"""
import logging
import smtplib
import ssl
from collections.abc import Mapping
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr

from config import settings
from domain.ports.courriel import ICourrielService

logger = logging.getLogger(__name__)

STARTTLS, SSL, AUCUNE = "starttls", "ssl", "aucune"


def masquer_adresse(adresse: str) -> str:
    """« a***@example.org » : l'adresse complète n'apparaît pas dans les journaux."""
    nom, _, domaine = adresse.partition("@")
    return f"{nom[:1]}***@{domaine}" if domaine else "***"


def _sans_saut_de_ligne(valeur: str) -> str:
    """Un en-tête ne peut pas contenir de saut de ligne (injection d'en-têtes)."""
    return " ".join(valeur.splitlines()).strip()


class SmtpCourrielService(ICourrielService):
    def __init__(self, host: str | None = None, port: int | None = None, securite: str | None = None,
                 utilisateur: str | None = None, mot_de_passe: str | None = None, expediteur: str | None = None,
                 timeout_s: float | None = None):
        self.host = host if host is not None else settings.smtp_host
        self.port = port or settings.smtp_port
        self.securite = securite or settings.smtp_securite
        self.utilisateur = utilisateur if utilisateur is not None else settings.smtp_utilisateur
        self.mot_de_passe = mot_de_passe if mot_de_passe is not None else settings.smtp_mot_de_passe
        self.expediteur = expediteur or settings.smtp_expediteur
        self.timeout_s = timeout_s or settings.smtp_timeout_s

    @property
    def configure(self) -> bool:
        return bool(self.host)

    def _message(self, destinataire: str, sujet: str, texte: str, html: str | None,
                 en_tetes: Mapping[str, str] | None) -> EmailMessage:
        message = EmailMessage()
        message["From"] = self.expediteur
        message["To"] = destinataire
        message["Subject"] = _sans_saut_de_ligne(sujet)
        message["Date"] = formatdate(localtime=False)
        domaine = parseaddr(self.expediteur)[1].partition("@")[2] or "greenguard.local"
        message["Message-ID"] = make_msgid(domain=domaine)
        message["Auto-Submitted"] = "auto-generated"   # RFC 3834 : pas de réponse automatique en retour
        for nom, valeur in (en_tetes or {}).items():
            message[_sans_saut_de_ligne(nom)] = _sans_saut_de_ligne(valeur)
        message.set_content(texte)
        if html:
            message.add_alternative(html, subtype="html")
        return message

    def _connexion(self) -> smtplib.SMTP:
        contexte = ssl.create_default_context()
        if self.securite == SSL:
            return smtplib.SMTP_SSL(self.host, self.port, timeout=self.timeout_s, context=contexte)
        connexion = smtplib.SMTP(self.host, self.port, timeout=self.timeout_s)
        if self.securite == STARTTLS:
            connexion.starttls(context=contexte)
        return connexion

    def envoyer(self, destinataire: str, sujet: str, texte: str, html: str | None = None,
                en_tetes: Mapping[str, str] | None = None) -> bool:
        if "\n" in destinataire or "\r" in destinataire or "@" not in destinataire:
            logger.warning("E-mail non envoyé : adresse de destinataire invalide.")
            return False
        if not self.configure:
            logger.info("SMTP non configuré : e-mail « %s » pour %s seulement journalisé.",
                        _sans_saut_de_ligne(sujet), masquer_adresse(destinataire))
            logger.debug("Contenu de l'e-mail non envoyé :\n%s", texte)
            return False
        try:
            message = self._message(destinataire, sujet, texte, html, en_tetes)
            with self._connexion() as connexion:
                if self.utilisateur:
                    connexion.login(self.utilisateur, self.mot_de_passe or "")
                connexion.send_message(message)
        except (smtplib.SMTPException, OSError, ValueError) as exc:
            logger.warning("Échec de l'envoi de l'e-mail à %s : %s", masquer_adresse(destinataire),
                           type(exc).__name__)
            return False
        logger.info("E-mail « %s » envoyé à %s.", _sans_saut_de_ligne(sujet), masquer_adresse(destinataire))
        return True
