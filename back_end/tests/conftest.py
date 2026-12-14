import os
import tempfile
from datetime import date, datetime, timedelta

import pytest

# Environnement de test fixé AVANT tout import applicatif (database.py et auth.py le lisent à l'import)
_DB_FILE = os.path.join(tempfile.mkdtemp(prefix="greenguard-tests-"), "test.db")
# TEST_DATABASE_URL permet de rejouer la suite sur PostgreSQL (CI) ; SQLite par défaut
os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL", f"sqlite:///{_DB_FILE}")
os.environ["SECRET_KEY"] = "cle-de-test-uniquement-0123456789abcdef"
os.environ["ENABLE_SCHEDULER"] = "false"
# TestClient parle HTTP : un cookie Secure ne serait jamais renvoyé
os.environ["COOKIE_SECURE"] = "false"
os.environ["ENABLE_DOCS"] = "true"
# Aucun service externe réel : ni suivi des erreurs, ni clé météo commerciale lue depuis un .env local
os.environ["ENVIRONNEMENT"] = "test"
os.environ["SENTRY_DSN"] = ""
os.environ["OPEN_METEO_API_KEY"] = ""

from fastapi.testclient import TestClient  # noqa: E402

from api.v1.endpoints.auth import limiteur_connexion, limiteur_inscription  # noqa: E402
from api.v1.endpoints.impact import limiteur_impact  # noqa: E402
from api.v1.endpoints.import_espaces import get_geocodage_service, limiteur_import  # noqa: E402
from api.v1.endpoints.meteo import get_meteo_service  # noqa: E402
from api.v1.endpoints.secheresse import get_vigieau_service, limiteur_actualisation  # noqa: E402
from domain.ports.geocodage import (  # noqa: E402
    GeocodageIndisponibleError,
    IGeocodageService,
    ResultatGeocodage,
)
from domain.ports.meteo import (  # noqa: E402
    ConditionsMeteo,
    IMeteoService,
    MeteoIndisponibleError,
    MeteoJournaliere,
    PrevisionJournaliere,
)
from domain.ports.vigieau import (  # noqa: E402
    IVigieauService,
    NiveauVigieau,
    VigieauIndisponibleError,
    VigieauInjoignableError,
)
from infrastructure.database import Base, SessionLocal, engine  # noqa: E402
from main import app  # noqa: E402

MOT_DE_PASSE = "motdepasse-solide-42"


class FausseMeteo(IMeteoService):
    """Météo déterministe : aucun appel réseau pendant les tests."""

    def __init__(self, et0: float = 5.0, pluie: float = 0.0, temperature: float = 22.0, disponible: bool = True):
        self.et0, self.pluie, self.temperature, self.disponible = et0, pluie, temperature, disponible
        self.appels = 0
        # Série passée (rattrapage) : valeurs par jour, sinon et0/pluie courants ; jours absents simulables
        self.serie: dict[date, tuple[float | None, float]] = {}
        self.jours_absents: set[date] = set()
        self.serie_disponible = True
        self.appels_serie: list[tuple[date, date]] = []
        # Prévision J..J+7 : par défaut et0 courant, sans pluie ; jours[décalage] = (et0, pluie, probabilité)
        self.prevision: dict[int, tuple[float | None, float, float | None]] = {}
        self.prevision_disponible = True
        self.aujourd_hui: date | None = None   # jour de départ de la prévision (sinon : aujourd'hui, Europe/Paris)
        self.appels_prevision: list[tuple[float, float]] = []
        # Température maximale prévue : par décalage (sinon None, inconnue) ; par point, prioritaire
        self.temperatures_max: dict[int, float] = {}
        self.temperatures_max_par_point: dict[tuple[float, float], dict[int, float]] = {}

    def recuperer_conditions_actuelles(self, latitude, longitude, maintenant: datetime) -> ConditionsMeteo:
        self.appels += 1
        if not self.disponible:
            raise MeteoIndisponibleError("indisponible")
        return ConditionsMeteo(
            city="Test", temperature_c=self.temperature, condition="Dégagé", ensoleillement_fort=True,
            humidite=55.0, pluie_jour_mm=self.pluie, et0_jour_mm=self.et0, source="test",
        )

    def recuperer_serie_journaliere(self, latitude, longitude, debut: date, fin: date) -> list[MeteoJournaliere]:
        self.appels_serie.append((debut, fin))
        if not self.serie_disponible:
            raise MeteoIndisponibleError("indisponible")
        jours = (debut + timedelta(days=i) for i in range((fin - debut).days + 1))
        return [
            MeteoJournaliere(jour=j, et0_mm=self.serie.get(j, (self.et0, self.pluie))[0],
                             pluie_mm=self.serie.get(j, (self.et0, self.pluie))[1], source="test-serie")
            for j in jours if j not in self.jours_absents
        ]


    def recuperer_prevision_journaliere(self, latitude, longitude) -> list[PrevisionJournaliere]:
        self.appels_prevision.append((latitude, longitude))
        if not self.prevision_disponible:
            raise MeteoIndisponibleError("indisponible")
        from config import settings
        debut = self.aujourd_hui or datetime.now(settings.fuseau).date()
        temperatures = self.temperatures_max_par_point.get((latitude, longitude), self.temperatures_max)
        return [
            PrevisionJournaliere(debut + timedelta(days=i), *self.prevision.get(i, (self.et0, 0.0, 0.0)),
                                 source="test-prevision", temperature_max_c=temperatures.get(i))
            for i in range(8)
        ]


class FausseVigieau(IVigieauService):
    """VigiEau simulé : aucune restriction par défaut ; niveau par point ou global, panne simulable."""

    def __init__(self, niveau: str = "aucune"):
        self.niveau = niveau
        self.par_point: dict[tuple[float, float], str] = {}
        self.disponible = True
        self.injoignable = False
        self.appels: list[tuple[float, float, str | None]] = []

    def niveau_au_point(self, latitude, longitude, type_zone) -> NiveauVigieau:
        self.appels.append((latitude, longitude, type_zone))
        if self.injoignable:
            raise VigieauInjoignableError("injoignable")
        if not self.disponible:
            raise VigieauIndisponibleError("indisponible")
        niveau = self.par_point.get((latitude, longitude), self.niveau)
        if niveau == "aucune":
            return NiveauVigieau(niveau="aucune", type_zone=type_zone)
        return NiveauVigieau(niveau=niveau, type_zone=type_zone, zone_nom="Zone test", zone_code="69_T",
                             arrete_identifiant="42", arrete_url="https://example.org/arrete.pdf")


@pytest.fixture(autouse=True)
def vigieau(monkeypatch):
    """Aucun appel réseau à VigiEau : API et worker reçoivent le même service simulé."""
    fausse = FausseVigieau()
    app.dependency_overrides[get_vigieau_service] = lambda: fausse
    monkeypatch.setattr("infrastructure.jobs.mise_a_jour_capteurs.VigieauService", lambda: fausse)
    return fausse


class FauxGeocodage(IGeocodageService):
    """Géocodage simulé : adresse trouvée à Lyon par défaut (score 0,95) ; réponse par « adresse|commune »,
    panne simulable. Les demandes reçues sont conservées (un appel = une liste)."""

    def __init__(self):
        self.defaut = ResultatGeocodage(trouve=True, latitude=45.7576, longitude=4.8317, score=0.95,
                                        libelle="Adresse test 69002 Lyon", type_resultat="housenumber",
                                        commune="Lyon")
        self.reponses: dict[str, ResultatGeocodage] = {}
        self.disponible = True
        self.appels: list[list] = []

    def geocoder(self, demandes):
        self.appels.append(list(demandes))
        if not self.disponible:
            raise GeocodageIndisponibleError("indisponible")
        return {d.cle: self.reponses.get(f"{d.adresse or ''}|{d.commune or ''}", self.defaut) for d in demandes}


@pytest.fixture(autouse=True)
def geocodage():
    """Aucun appel réseau au géocodage de l'IGN."""
    faux = FauxGeocodage()
    app.dependency_overrides[get_geocodage_service] = lambda: faux
    return faux


@pytest.fixture(autouse=True)
def base_vierge():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    limiteur_connexion.reinitialiser()
    limiteur_inscription.reinitialiser()
    limiteur_actualisation.reinitialiser()
    limiteur_impact.reinitialiser()
    limiteur_import.reinitialiser()
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def db():
    session = SessionLocal()
    yield session
    session.close()


@pytest.fixture
def meteo():
    fausse = FausseMeteo()
    app.dependency_overrides[get_meteo_service] = lambda: fausse
    return fausse


@pytest.fixture
def client(meteo):
    return TestClient(app)


def connecter(client: TestClient, email: str) -> dict:
    r = client.post("/api/v1/auth/login", data={"username": email, "password": MOT_DE_PASSE})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def creer_compte(client: TestClient, email: str = "alice@example.com", **champs) -> dict:
    """Inscrit (nouvelle organisation, rôle admin) puis connecte un utilisateur ; renvoie les en-têtes."""
    r = client.post("/api/v1/auth/register",
                    json={"name": "Alice", "email": email, "password": MOT_DE_PASSE, **champs})
    assert r.status_code == 201, r.text
    return connecter(client, email)


def ajouter_membre(client: TestClient, db, headers_admin: dict, email: str, role: str) -> dict:
    """Ajoute un membre à l'organisation de l'admin (en base : l'invitation n'existe pas encore)."""
    from api.deps.auth import get_password_hash
    from domain.models import User

    organisation_id = client.get("/api/v1/users/me", headers=headers_admin).json()["organisation"]["id"]
    db.add(User(name=email.split("@")[0], email=email, hashed_password=get_password_hash(MOT_DE_PASSE),
                organisation_id=organisation_id, role=role))
    db.commit()
    return connecter(client, email)


def creer_espace(client: TestClient, headers: dict, **champs) -> dict:
    payload = {"nom": "Parc Test", "latitude": 45.76, "longitude": 4.83, "surface_m2": 1000, **champs}
    r = client.post("/api/v1/espaces-verts/", json=payload, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()
