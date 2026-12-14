import logging
from contextlib import asynccontextmanager

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.deps.auth import EN_TETE_CSRF
from api.middleware import installer_middlewares
from api.v1.endpoints import (
    auth,
    capteurs,
    catalogue,
    espaces_verts,
    health,
    impact,
    import_espaces,
    interventions,
    meteo,
    notifications,
    organisations,
    plantations,
    secheresse,
    tournees,
    user,
    vegetal,
    zones,
)
from config import settings
from infrastructure.database import engine
from infrastructure.jobs.planification import planifier_taches
from infrastructure.logging_config import configurer_logs
from infrastructure.rls import avertir_si_rls_inoperante
from infrastructure.services.meteo_open_meteo import avertir_licence_meteo
from infrastructure.suivi_erreurs import initialiser_suivi_erreurs

VERSION = "1.0.0-rc1"

configurer_logs(settings.log_level, settings.log_format)
logger = logging.getLogger("greenguard")
# Suivi des erreurs (Sentry/GlitchTip) : seulement si SENTRY_DSN est défini, sans données personnelles
initialiser_suivi_erreurs("api", VERSION)

# Le schéma de la base est géré exclusivement par Alembic (`alembic upgrade head`).
# Les tâches planifiées tournent dans le service worker (worker.py) ; ENABLE_SCHEDULER=true
# ne sert qu'au développement local sans worker.


@asynccontextmanager
async def lifespan(_: FastAPI):
    avertir_si_rls_inoperante(engine)
    avertir_licence_meteo()
    scheduler = None
    if settings.enable_scheduler:
        scheduler = BackgroundScheduler(timezone="UTC")
        planifier_taches(scheduler)
        scheduler.start()
        logger.info("Scheduler intégré démarré (mode développement).")
    yield
    if scheduler:
        scheduler.shutdown()


# Documentation interactive fermée en production : sans schéma OpenAPI, /docs et /redoc répondent 404
app = FastAPI(
    title="GreenGuard API",
    version=VERSION,
    lifespan=lifespan,
    docs_url="/docs" if settings.enable_docs else None,
    redoc_url="/redoc" if settings.enable_docs else None,
    openapi_url="/openapi.json" if settings.enable_docs else None,
)

installer_middlewares(app)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,  # cookie de session
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type", EN_TETE_CSRF],
    expose_headers=["X-Request-ID", "Retry-After", "Content-Disposition"],
)

# ADR-1 : le préfixe d'un router est défini ici et nulle part ailleurs.
API = "/api/v1"
app.include_router(auth.router, prefix=f"{API}/auth", tags=["Auth"])
app.include_router(user.router, prefix=f"{API}/users", tags=["Utilisateurs"])
app.include_router(organisations.router, prefix=f"{API}/organisations", tags=["Organisations"])
# Avant les routes /{espace_id} : /import et /import/modele.csv ne doivent jamais être lus comme un identifiant
app.include_router(import_espaces.router, prefix=f"{API}/espaces-verts", tags=["Import du patrimoine"])
app.include_router(espaces_verts.router, prefix=f"{API}/espaces-verts", tags=["Espaces verts"])
app.include_router(plantations.router, prefix=f"{API}/espaces-verts", tags=["Plantations"])
app.include_router(plantations.router_organisation, prefix=f"{API}/plantations", tags=["Plantations"])
app.include_router(tournees.router, prefix=f"{API}/tournees", tags=["Tournées d'arrosage"])
app.include_router(zones.router, prefix=f"{API}/zones", tags=["Zones intelligentes"])
app.include_router(capteurs.router, prefix=f"{API}/capteurs", tags=["Capteurs"])
app.include_router(catalogue.router, prefix=f"{API}/catalogue", tags=["Catalogue botanique"])
app.include_router(interventions.router, prefix=f"{API}/interventions", tags=["Interventions"])
app.include_router(notifications.router, prefix=f"{API}/notifications", tags=["Notifications"])
app.include_router(meteo.router, prefix=f"{API}/meteo", tags=["Météo"])
app.include_router(secheresse.router, prefix=f"{API}/secheresse", tags=["Mode sécheresse"])
app.include_router(vegetal.router, prefix=f"{API}/vegetal", tags=["Indicateurs végétaux"])
app.include_router(impact.router, prefix=f"{API}/impact", tags=["Impact et comptabilité de l'eau"])
app.include_router(health.router, prefix=f"{API}/health", tags=["Santé"])


@app.get("/", include_in_schema=False)
def racine():
    return {"status": "online", "project": "GreenGuard", "version": VERSION}
