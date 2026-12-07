"""Job quotidien : point du matin envoyé par e-mail aux membres abonnés (POINT_DU_MATIN_HEURE, 7 h par défaut,
heure du fuseau métier FUSEAU_HORAIRE, Europe/Paris par défaut).

Comme le job horaire, il sert toutes les organisations : seule la liste des organisations ayant au moins un
abonné est lue hors contexte RLS, puis chacune est traitée dans son propre contexte. Un abonné ne reçoit qu'un
point par jour (users.point_du_matin_envoye_le), même si le job est relancé ; sans serveur SMTP configuré, rien
n'est marqué envoyé (les messages sont seulement journalisés). Sans APP_URL (ni FRONTEND_URL), rien n'est envoyé :
un e-mail sans lien de désabonnement n'est pas acceptable.
"""
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import quote

from sqlalchemy import or_
from sqlalchemy.orm import Session

from application.use_cases.generer_bilans_hydriques_journaliers import bornes_du_jour
from application.use_cases.point_du_matin import Abonne, envoyer_point_du_matin, point_de_l_organisation
from application.use_cases.secheresse import etat_secheresse, restrictions_en_vigueur
from application.use_cases.tournees import tournee_du_jour
from config import settings
from domain.logic.secheresse import regles_depuis_parametres
from domain.logic.tournees import parametres_tournee
from domain.models import Organisation, User
from domain.ports.courriel import ICourrielService
from domain.ports.meteo import IMeteoService
from infrastructure.database import SessionLocal
from infrastructure.repositories.espace_vert_repository_impl import EspaceVertRepositoryImpl
from infrastructure.repositories.intervention_repository_impl import InterventionRepositoryImpl
from infrastructure.repositories.restriction_secheresse_repository_impl import RestrictionSecheresseRepositoryImpl
from infrastructure.rls import CLE_ORGANISATION, contournement_rls, definir_organisation
from infrastructure.services.capteur_hybrid_service import CapteurHybridService
from infrastructure.services.courriel import SmtpCourrielService
from infrastructure.services.jeton_desabonnement import creer_jeton
from infrastructure.services.meteo_open_meteo import OpenMeteoService

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RapportPointDuMatin:
    organisations: int = 0
    abonnes: int = 0
    envoyes: int = 0


def lien_desabonnement(app_url: str, user_id: int) -> str:
    return f"{app_url.rstrip('/')}/desabonnement?jeton={quote(creer_jeton(user_id), safe='')}"


def _abonnes_a_servir(db: Session, aujourd_hui, organisation_id: int | None = None):
    requete = db.query(User).filter(
        User.point_du_matin.is_(True), User.is_active.is_(True),
        or_(User.point_du_matin_envoye_le.is_(None), User.point_du_matin_envoye_le < aujourd_hui),
    )
    if organisation_id is not None:
        requete = requete.filter(User.organisation_id == organisation_id)
    return requete


def _traiter_organisation(db: Session, organisation_id: int, meteo_service: IMeteoService,
                          courriel_service: ICourrielService, app_url: str, maintenant: datetime) -> tuple[int, int]:
    fuseau = settings.fuseau
    aujourd_hui = maintenant.astimezone(fuseau).date()
    abonnes = _abonnes_a_servir(db, aujourd_hui, organisation_id).order_by(User.id).all()
    if not abonnes:
        return 0, 0
    organisation = db.get(Organisation, organisation_id)
    parametres = organisation.parametres if organisation else None
    regles = regles_depuis_parametres(parametres)
    depot = EspaceVertRepositoryImpl(db)
    resumes = depot.list_resume_par_organisation(organisation_id)
    restriction_repo = RestrictionSecheresseRepositoryImpl(db)
    debut, fin = bornes_du_jour(aujourd_hui, fuseau)
    tournee = tournee_du_jour(
        espaces=resumes, capteur_service=CapteurHybridService(db), meteo_service=meteo_service, regles=regles,
        restrictions=restrictions_en_vigueur([e.id for e in resumes], aujourd_hui, restriction_repo),
        parametres=parametres_tournee(parametres),
        arrosages_du_jour=InterventionRepositoryImpl(db).arrosages_realises(organisation_id, debut, fin),
        fuseau=fuseau, maintenant=maintenant,
    )
    etat = etat_secheresse(depot.list_par_organisation(organisation_id), restriction_repo, regles, fuseau, maintenant)
    point = point_de_l_organisation(organisation.nom if organisation else "votre organisation", tournee, etat)
    servis = set(envoyer_point_du_matin(
        point, [Abonne(user_id=u.id, email=u.email) for u in abonnes], courriel_service, app_url,
        lambda user_id: lien_desabonnement(app_url, user_id),
    ))
    for abonne in abonnes:
        if abonne.id in servis:
            abonne.point_du_matin_envoye_le = aujourd_hui
    db.commit()
    return len(abonnes), len(servis)


def executer_point_du_matin(db: Session, meteo_service: IMeteoService | None = None,
                            courriel_service: ICourrielService | None = None,
                            maintenant: datetime | None = None) -> RapportPointDuMatin:
    maintenant = maintenant or datetime.now(UTC)
    app_url = settings.app_url
    if not app_url:
        logger.warning("Point du matin non envoyé : APP_URL (ou FRONTEND_URL) manquante, les liens de l'e-mail "
                       "(application, désabonnement) ne peuvent pas être construits.")
        return RapportPointDuMatin()
    meteo_service = meteo_service or OpenMeteoService()
    courriel_service = courriel_service or SmtpCourrielService()
    aujourd_hui = maintenant.astimezone(settings.fuseau).date()

    with contournement_rls(db):
        organisations = sorted({id_ for (id_,) in _abonnes_a_servir(db, aujourd_hui)
                                .with_entities(User.organisation_id).distinct()})

    contexte_initial = db.info.get(CLE_ORGANISATION)
    abonnes = envoyes = 0
    try:
        for organisation_id in organisations:
            definir_organisation(db, organisation_id)
            try:
                a, e = _traiter_organisation(db, organisation_id, meteo_service, courriel_service, app_url, maintenant)
            except Exception:
                # Une organisation en échec ne prive pas les autres de leur point du matin
                db.rollback()
                logger.exception("Échec du point du matin de l'organisation %s.", organisation_id)
                continue
            abonnes, envoyes = abonnes + a, envoyes + e
    finally:
        definir_organisation(db, contexte_initial)

    if abonnes and not courriel_service.configure:
        logger.info("SMTP non configuré : %d point(s) du matin journalisé(s), aucun envoyé.", abonnes)
    logger.info("Point du matin : %d organisation(s), %d abonné(s), %d e-mail(s) envoyé(s).",
                len(organisations), abonnes, envoyes)
    return RapportPointDuMatin(organisations=len(organisations), abonnes=abonnes, envoyes=envoyes)


def run_point_du_matin() -> None:
    """Point d'entrée du scheduler : ne laisse jamais une exception tuer le job, mais la journalise."""
    db = SessionLocal()
    try:
        executer_point_du_matin(db)
    except Exception:
        db.rollback()
        logger.exception("Échec du point du matin.")
    finally:
        db.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_point_du_matin()
