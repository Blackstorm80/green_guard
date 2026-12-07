from abc import ABC, abstractmethod
from collections.abc import Mapping


class ICourrielService(ABC):
    """Envoi d'un e-mail (texte et, si fourni, HTML). Ne lève jamais : un échec est journalisé et renvoie False.

    Sans serveur SMTP configuré, le message est seulement journalisé (renvoie False : rien n'est parti)."""

    @property
    @abstractmethod
    def configure(self) -> bool:
        """Vrai si un serveur SMTP est configuré (sinon, les envois sont seulement journalisés)."""

    @abstractmethod
    def envoyer(self, destinataire: str, sujet: str, texte: str, html: str | None = None,
                en_tetes: Mapping[str, str] | None = None) -> bool: ...
