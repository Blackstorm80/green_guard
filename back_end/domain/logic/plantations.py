"""Plantations sous garantie de reprise : statuts, fin de garantie, taux de reprise. Calculs purs.

Statuts : en_garantie (reprise pas encore constatée), reprise (garantie levée, végétaux repris), echec (morts,
non remplacés), remplacee (morts, remplacés au titre de la garantie : le remplacement est une nouvelle
plantation, avec sa propre garantie).

Taux de reprise d'une année de plantation = végétaux repris / végétaux dont l'issue est connue (repris, en échec
ou remplacés), pondéré par le nombre de végétaux de chaque plantation. Les plantations encore en garantie
n'entrent pas dans le taux : elles sont comptées à part.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from domain.logic.secheresse import ajouter_annees

EN_GARANTIE, REPRISE, ECHEC, REMPLACEE = "en_garantie", "reprise", "echec", "remplacee"
STATUTS_PLANTATION = (EN_GARANTIE, REPRISE, ECHEC, REMPLACEE)
# Végétaux encore en place : seuls ceux-là ouvrent la dérogation sécheresse « jeunes plantations »
STATUTS_VIVANTS = (EN_GARANTIE, REPRISE)
# Garantie de reprise usuelle des marchés de plantation : une année de végétation
DUREE_GARANTIE_ANS_DEFAUT = 1


def fin_garantie_par_defaut(date_plantation: date) -> date:
    return ajouter_annees(date_plantation, DUREE_GARANTIE_ANS_DEFAUT)


def garantie_a_constater(statut: str, fin_garantie: date | None, aujourd_hui: date) -> bool:
    """Garantie échue sans constat de reprise : à visiter avant de lever la garantie auprès de l'entreprise."""
    return statut == EN_GARANTIE and fin_garantie is not None and fin_garantie < aujourd_hui


def date_plantation_effective(date_propre: date | None, derniere_plantation: date | None) -> date | None:
    """Date retenue pour la dérogation « jeunes plantations » : celle saisie sur l'espace, sinon la plus
    récente de ses plantations encore en place."""
    return date_propre if date_propre is not None else derniere_plantation


@dataclass(frozen=True)
class LignePlantation:
    annee: int
    statut: str
    nombre: int


@dataclass(frozen=True)
class TauxReprise:
    annee: int | None   # None : toutes années confondues
    plantations: int
    vegetaux: int
    en_garantie: int
    repris: int
    echecs: int
    remplaces: int

    @property
    def issue_connue(self) -> int:
        return self.repris + self.echecs + self.remplaces

    @property
    def taux_reprise(self) -> float | None:
        """Part (0 à 1) des végétaux repris parmi ceux dont l'issue est connue ; None sans issue connue."""
        return round(self.repris / self.issue_connue, 4) if self.issue_connue else None


def _agreger(annee: int | None, lignes: list[LignePlantation]) -> TauxReprise:
    par_statut = {statut: 0 for statut in STATUTS_PLANTATION}
    for ligne in lignes:
        par_statut[ligne.statut] = par_statut.get(ligne.statut, 0) + max(0, ligne.nombre)
    return TauxReprise(
        annee=annee, plantations=len(lignes), vegetaux=sum(par_statut.values()),
        en_garantie=par_statut[EN_GARANTIE], repris=par_statut[REPRISE], echecs=par_statut[ECHEC],
        remplaces=par_statut[REMPLACEE],
    )


def taux_de_reprise(lignes: Iterable[LignePlantation]) -> tuple[list[TauxReprise], TauxReprise]:
    """Taux par année de plantation (croissante) et taux global."""
    toutes = list(lignes)
    par_annee: dict[int, list[LignePlantation]] = {}
    for ligne in toutes:
        par_annee.setdefault(ligne.annee, []).append(ligne)
    return [_agreger(annee, par_annee[annee]) for annee in sorted(par_annee)], _agreger(None, toutes)
