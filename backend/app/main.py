import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routers import health
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import setup_logging

from app.api.routers import (
    auth, health, infrastructure, monitoring, sustainability, optimization, scenarios, ml,
)


def create_app() -> FastAPI:
    settings = get_settings()
    setup_logging(settings.log_level)

    app = FastAPI(
        title=settings.app_name,
        description="Central backend for the GreenOps platform",
        version="0.1.0",
        debug=settings.debug,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health.router, prefix="/api")
    app.include_router(auth.router, prefix="/api")
   
    register_exception_handlers(app)
   
    app.include_router(infrastructure.router, prefix="/api/v1")
    app.include_router(monitoring.router, prefix="/api/v1")
    app.include_router(sustainability.router, prefix="/api/v1")
    app.include_router(optimization.router, prefix="/api/v1")
    app.include_router(scenarios.router, prefix="/api/v1")

    app.include_router(ml.router, prefix="/api/v1")
    logging.getLogger(__name__).info("%s started in %s mode", settings.app_name, settings.app_env)
    return app


app = create_app()