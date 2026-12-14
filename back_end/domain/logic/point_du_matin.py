"""Point du matin : récapitulatif quotidien envoyé par e-mail aux membres abonnés. Rédaction pure (texte + HTML).

Contenu : espaces à arroser aujourd'hui (critiques signalés, litres, plage horaire à éviter), nombre d'espaces à
arroser demain au plus tard, espaces dont l'arrosage est interdit par l'arrêté sécheresse, niveau sécheresse de
l'organisation, lien vers l'application et lien de désabonnement.
Aucune donnée sensible : ni nom de personne, ni adresse, ni identifiant ; seulement des noms d'espaces publics,
des volumes et des niveaux de restriction. Toute valeur saisie par un utilisateur est échappée dans le HTML.
"""
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, time
from html import escape

from domain.logic.prevision import formater_jour
from domain.logic.secheresse import AUCUNE, LIBELLES_NIVEAU, formater_plage_texte

# Au-delà, la liste est tronquée (« … et 12 autres ») : le détail complet est dans l'application
ARRETS_AFFICHES_MAX = 15


@dataclass(frozen=True)
class ArretDuMatin:
    nom: str
    critique: bool
    litres: float | None = None
    plage_interdite: str | None = None     # « 11:00–18:00 » : arroser en dehors


@dataclass(frozen=True)
class EspaceInterdit:
    nom: str
    motif: str


@dataclass(frozen=True)
class PointDuMatin:
    jour: date
    organisation: str
    a_arroser: Sequence[ArretDuMatin] = ()          # aujourd'hui, par ordre de priorité
    a_arroser_demain: int = 0
    interdits: Sequence[EspaceInterdit] = ()
    niveau_secheresse_max: str = AUCUNE
    espaces_interdits_secheresse: int = 0           # interdits toute la journée par l'arrêté
    espaces_avec_plage: int = 0                     # arrosage permis hors d'une plage horaire
    espaces_niveau_inconnu: int = 0
    avertissements: Sequence[str] = field(default_factory=tuple)

    @property
    def critiques(self) -> int:
        return sum(1 for arret in self.a_arroser if arret.critique)


@dataclass(frozen=True)
class Courriel:
    sujet: str
    texte: str
    html: str


def _pluriel(nombre: int, singulier: str, pluriel: str | None = None) -> str:
    return f"{nombre} {singulier if nombre <= 1 else (pluriel or singulier + 's')}"


def _litres(valeur: float) -> str:
    return f"{round(valeur):,}".replace(",", " ") + " L"


def plage_lisible(plage: str) -> str:
    """« 11:00–18:00 » (API) → « 11 h–18 h » ; valeur non reconnue rendue telle quelle."""
    try:
        debut, fin = (time.fromisoformat(partie.strip()) for partie in plage.replace("-", "–").split("–"))
    except ValueError:
        return plage
    return formater_plage_texte((debut, fin))


def _detail_arret(arret: ArretDuMatin) -> str:
    morceaux = ["critique" if arret.critique else "à arroser aujourd'hui"]
    if arret.litres is not None:
        morceaux.append(_litres(arret.litres))
    if arret.plage_interdite:
        morceaux.append(f"hors {plage_lisible(arret.plage_interdite)}")
    return ", ".join(morceaux)


def sujet_du_point(point: PointDuMatin) -> str:
    jour = formater_jour(point.jour)
    if not point.a_arroser:
        return f"Point du matin du {jour} : rien à arroser aujourd'hui"
    sujet = f"Point du matin du {jour} : {_pluriel(len(point.a_arroser), 'espace')} à arroser"
    if point.critiques:
        sujet += f" (dont {_pluriel(point.critiques, 'critique')})"
    return sujet


def _phrase_secheresse(point: PointDuMatin) -> str:
    if point.niveau_secheresse_max == AUCUNE and not point.espaces_niveau_inconnu:
        return "Sécheresse : aucune restriction en vigueur sur vos espaces."
    phrase = f"Sécheresse : niveau le plus élevé sur vos espaces : {LIBELLES_NIVEAU[point.niveau_secheresse_max]}."
    if point.espaces_interdits_secheresse:
        phrase += f" {_pluriel(point.espaces_interdits_secheresse, 'espace')} interdit(s) d'arrosage toute la journée."
    if point.espaces_avec_plage:
        phrase += f" {_pluriel(point.espaces_avec_plage, 'espace')} avec une plage horaire interdite."
    if point.espaces_niveau_inconnu:
        phrase += (f" Niveau VigiEau inconnu pour {_pluriel(point.espaces_niveau_inconnu, 'espace')} : "
                   "vérifiez l'arrêté en vigueur.")
    return phrase


def _sections(point: PointDuMatin) -> list[tuple[str, list[str]]]:
    """(titre, lignes) de chaque section, communes au texte et au HTML (valeurs non échappées)."""
    sections: list[tuple[str, list[str]]] = []
    if point.a_arroser:
        lignes = [f"{a.nom} : {_detail_arret(a)}" for a in point.a_arroser[:ARRETS_AFFICHES_MAX]]
        reste = len(point.a_arroser) - ARRETS_AFFICHES_MAX
        if reste > 0:
            lignes.append(f"… et {_pluriel(reste, 'autre')} (voir la tournée dans l'application)")
        sections.append((f"À arroser aujourd'hui ({len(point.a_arroser)})", lignes))
    else:
        sections.append(("À arroser aujourd'hui", ["Aucun espace à arroser aujourd'hui."]))
    if point.a_arroser_demain:
        sections.append(("À prévoir", [f"{_pluriel(point.a_arroser_demain, 'espace')} à arroser demain au plus tard."]))
    if point.interdits:
        lignes = [f"{e.nom} : {e.motif}" for e in point.interdits[:ARRETS_AFFICHES_MAX]]
        reste = len(point.interdits) - ARRETS_AFFICHES_MAX
        if reste > 0:
            lignes.append(f"… et {_pluriel(reste, 'autre')}")
        sections.append(("Besoin d'eau, mais arrosage interdit (arrêté sécheresse)", lignes))
    sections.append(("Sécheresse", [_phrase_secheresse(point)]))
    if point.avertissements:
        sections.append(("À savoir", list(point.avertissements)))
    return sections


def rediger_point_du_matin(point: PointDuMatin, lien_application: str, lien_desabonnement: str) -> Courriel:
    jour = formater_jour(point.jour)
    introduction = f"Voici le point du matin de {point.organisation} pour le {jour}."
    pied = "Vous recevez ce message parce que vous avez activé le point du matin dans vos paramètres GreenGuard."
    sections = _sections(point)

    texte = ["Bonjour,", "", introduction, ""]
    for titre, lignes in sections:
        texte.append(f"{titre} :")
        texte.extend(f"- {ligne}" for ligne in lignes)
        texte.append("")
    texte += [f"Ouvrir GreenGuard : {lien_application}", "", "--", pied,
              f"Se désabonner : {lien_desabonnement}", ""]

    html = [
        '<!doctype html><html lang="fr"><head><meta charset="utf-8">',
        f"<title>{escape(sujet_du_point(point))}</title></head>",
        '<body style="font-family: Arial, sans-serif; font-size: 15px; line-height: 1.5; margin: 0; padding: 16px;">',
        "<p>Bonjour,</p>",
        f"<p>{escape(introduction)}</p>",
    ]
    for titre, lignes in sections:
        html.append(f'<h2 style="font-size: 17px; margin: 20px 0 6px;">{escape(titre)}</h2>')
        html.append("<ul>" + "".join(f"<li>{escape(ligne)}</li>" for ligne in lignes) + "</ul>")
    html += [
        f'<p><a href="{escape(lien_application, quote=True)}">Ouvrir GreenGuard</a></p>',
        f'<hr><p style="font-size: 13px;">{escape(pied)} '
        f'<a href="{escape(lien_desabonnement, quote=True)}">Se désabonner du point du matin</a>.</p>',
        "</body></html>",
    ]
    return Courriel(sujet=sujet_du_point(point), texte="\n".join(texte), html="\n".join(html))
