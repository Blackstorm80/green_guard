"""Jeton signé du lien de désabonnement d'un e-mail (JWT HS256, clé SECRET_KEY).

Le jeton ne porte que l'identifiant du compte et l'objet du désabonnement (ni adresse ni nom) ; son type
« desabonnement » l'empêche de servir de jeton de session, et inversement. Il permet seulement de se
désabonner : valable un an, pour qu'un ancien e-mail reste utilisable.
"""
from datetime import UTC, datetime, timedelta

import jwt

from config import settings

ALGORITHME = "HS256"
TYPE_JETON = "desabonnement"
POINT_DU_MATIN = "point_du_matin"
OBJETS = (POINT_DU_MATIN,)
DUREE_VALIDITE = timedelta(days=365)


class JetonInvalideError(ValueError):
    """Jeton absent, falsifié, expiré ou d'un autre type."""


def creer_jeton(user_id: int, objet: str = POINT_DU_MATIN, maintenant: datetime | None = None) -> str:
    maintenant = maintenant or datetime.now(UTC)
    charge = {"sub": str(user_id), "type": TYPE_JETON, "objet": objet, "iat": maintenant,
              "exp": maintenant + DUREE_VALIDITE}
    return jwt.encode(charge, settings.secret_key, algorithm=ALGORITHME)


def lire_jeton(jeton: str) -> tuple[int, str]:
    """(identifiant du compte, objet) ; lève JetonInvalideError."""
    try:
        charge = jwt.decode(jeton, settings.secret_key, algorithms=[ALGORITHME],
                            options={"require": ["exp", "sub", "type"]})
    except jwt.PyJWTError:
        raise JetonInvalideError("Lien de désabonnement invalide ou expiré.") from None
    if charge.get("type") != TYPE_JETON or charge.get("objet") not in OBJETS:
        raise JetonInvalideError("Lien de désabonnement invalide ou expiré.")
    try:
        return int(charge["sub"]), charge["objet"]
    except (TypeError, ValueError):
        raise JetonInvalideError("Lien de désabonnement invalide ou expiré.") from None
