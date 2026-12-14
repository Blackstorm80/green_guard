"""Plantations sous garantie : saisie, constat de reprise, taux de reprise de l'organisation.

L'espace est déjà contrôlé sur l'organisation par l'appelant. La plus récente des plantations encore en place
alimente la dérogation sécheresse « jeunes plantations » d'un espace sans date de plantation propre
(application/use_cases/secheresse.py).
"""
from application.dto.plantations import TauxRepriseDTO, TauxReprisesDTO
from domain.logic.droits import champs_plantation_interdits
from domain.logic.plantations import EN_GARANTIE, fin_garantie_par_defaut, taux_de_reprise
from domain.models import EspaceVert, Plantation
from domain.ports.plantation_repository import IPlantationRepository

METHODE_TAUX = ("Taux de reprise = végétaux repris / végétaux dont l'issue est connue (repris, en échec ou "
                "remplacés au titre de la garantie), pondéré par le nombre de végétaux et calculé par année de "
                "plantation. Les plantations encore en garantie sont comptées à part.")


class PlantationInvalideError(ValueError):
    pass


class ModificationNonAutoriseeError(PermissionError):
    pass


def _verifier_dates(plantation: Plantation) -> None:
    if plantation.fin_garantie < plantation.date_plantation:
        raise PlantationInvalideError("La fin de garantie ne peut pas précéder la date de plantation.")


def creer_plantation(repo: IPlantationRepository, espace: EspaceVert, champs: dict, auteur_id: int) -> Plantation:
    champs = dict(champs)
    if champs.get("fin_garantie") is None:
        champs["fin_garantie"] = fin_garantie_par_defaut(champs["date_plantation"])
    plantation = Plantation(**champs, espace_id=espace.id, cree_par=auteur_id)
    plantation.statut = plantation.statut or EN_GARANTIE
    _verifier_dates(plantation)
    repo.ajouter(plantation)
    repo.valider()
    return plantation


def modifier_plantation(repo: IPlantationRepository, plantation: Plantation, champs: dict, role: str) -> Plantation:
    """Lève ModificationNonAutoriseeError (champ réservé au gestionnaire) et PlantationInvalideError."""
    interdits = champs_plantation_interdits(role, set(champs))
    if interdits:
        raise ModificationNonAutoriseeError(
            f"Modification réservée au gestionnaire : {', '.join(sorted(interdits))}.")
    for champ, valeur in champs.items():
        setattr(plantation, champ, valeur)
    _verifier_dates(plantation)
    repo.valider()
    return plantation


def supprimer_plantation(repo: IPlantationRepository, plantation: Plantation) -> None:
    repo.supprimer(plantation)
    repo.valider()


def taux_de_reprise_organisation(repo: IPlantationRepository, organisation_id: int) -> TauxReprisesDTO:
    par_annee, ensemble = taux_de_reprise(repo.lignes_taux(organisation_id))

    def lire(taux) -> TauxRepriseDTO:
        return TauxRepriseDTO(annee=taux.annee, plantations=taux.plantations, vegetaux=taux.vegetaux,
                              en_garantie=taux.en_garantie, repris=taux.repris, echecs=taux.echecs,
                              remplaces=taux.remplaces, issue_connue=taux.issue_connue,
                              taux_reprise=taux.taux_reprise)
    return TauxReprisesDTO(par_annee=[lire(t) for t in par_annee], ensemble=lire(ensemble), methode=METHODE_TAUX)
