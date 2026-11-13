"""FastAPI Application Factory & Uvicorn Entrypoint for GreenOps ML API (Phase 5)."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator, Optional

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from ml.api.dependencies import (
    ExperimentalFeatureDisabledError,
    InvalidTelemetryError,
    MLModelRegistry,
    ModelUnavailableError,
    TelemetryHistoryError,
    sanitize_error_message,
)
from ml.api.routes.ml_routes import ml_router

logger = logging.getLogger(__name__)


def create_app(registry: Optional[MLModelRegistry] = None) -> FastAPI:
    """Create configured FastAPI application with single-process lifespan model loading."""

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        reg = registry if registry is not None else MLModelRegistry()
        reg.load_models()
        application.state.ml_registry = reg
        yield

    application = FastAPI(
        title="GreenOps ML Inference API",
        version="1.0.0",
        description=(
            "FastAPI serving layer for GreenOps Isolation Forest anomaly detection, "
            "15-minute CPU/RAM forecasting, and unsupervised K-Means workload clustering."
        ),
        lifespan=lifespan,
    )
    application.include_router(ml_router)

    @application.exception_handler(InvalidTelemetryError)
    async def _handle_invalid_telemetry(
        _request: Request, exc: InvalidTelemetryError
    ) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": sanitize_error_message(str(exc))})

    @application.exception_handler(TelemetryHistoryError)
    async def _handle_history_error(
        _request: Request, exc: TelemetryHistoryError
    ) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": sanitize_error_message(str(exc))})

    @application.exception_handler(ExperimentalFeatureDisabledError)
    async def _handle_disabled_experimental(
        _request: Request, exc: ExperimentalFeatureDisabledError
    ) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": sanitize_error_message(str(exc))})

    @application.exception_handler(ModelUnavailableError)
    async def _handle_model_unavailable(
        _request: Request, exc: ModelUnavailableError
    ) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": sanitize_error_message(str(exc))})

    @application.exception_handler(Exception)
    async def _handle_unexpected(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error inside GreenOps ML API: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content={"detail": "Internal ML inference error."})

    return application


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "ml.api.main:app",
        host="127.0.0.1",
        port=8000,
        workers=1,
    )

