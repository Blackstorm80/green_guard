"""Échanges avec les tableurs (CSV) : protection contre l'injection de formules. Calculs purs.

Une cellule commençant par =, +, -, @, une tabulation ou un retour chariot est interprétée comme une formule par
Excel, LibreOffice ou Google Sheets (CSV injection, OWASP). À l'export, une telle cellule est préfixée d'une
apostrophe ; à l'import, un texte de ce type est refusé.
"""

DEBUTS_FORMULE = ("=", "+", "-", "@", "\t", "\r")


def ressemble_a_une_formule(texte: str | None) -> bool:
    return bool(texte) and texte.startswith(DEBUTS_FORMULE)


def cellule_sure(valeur) -> str:
    """Texte d'une cellule d'export, neutralisé s'il pourrait être interprété comme une formule."""
    texte = "" if valeur is None else str(valeur)
    return f"'{texte}" if ressemble_a_une_formule(texte) else texte
