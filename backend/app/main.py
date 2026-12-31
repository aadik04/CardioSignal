"""Application factory.

Run from the repository root::

    python -m uvicorn backend.app.main:app --port 8765
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from logging.handlers import RotatingFileHandler

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

from research_engine import __version__
from research_engine.core import EngineError

from .api import analysis, designs, experiments, recordings, system
from .api.dependencies import Services
from .database.store import Store
from .errors import ConflictError, NotFoundError
from .services.designs import DesignService
from .services.experiments import ExperimentService
from .services.project import ProjectService
from .services.recordings import RecordingService
from .settings import Settings, load_settings


def _problem(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


def _validation_message(error: RequestValidationError) -> str:
    parts = []
    for item in error.errors()[:5]:
        location = " > ".join(str(part) for part in item["loc"] if part != "body")
        text = item["msg"].removeprefix("Value error, ")
        parts.append(f"{location}: {text}" if location else text)
    return "; ".join(parts)


class Interface(StaticFiles):
    """The built interface. Addresses of its pages all lead to ``index.html``."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            return await super().get_response(path, scope)
        except HTTPException as error:
            is_page = "." not in path.rsplit("/", 1)[-1] and path.split("/")[0] != "api"
            if error.status_code != 404 or not is_page:
                raise
            return await super().get_response("index.html", scope)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build an application around one data folder."""
    settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        settings.create_directories()
        handler = RotatingFileHandler(settings.logs / "backend.log", maxBytes=2_000_000,
                                      backupCount=3, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        logger = logging.getLogger("cardiosignal")
        logger.setLevel(logging.INFO)
        logger.addHandler(handler)
        store = Store(settings.database)
        recording_service = RecordingService(settings, store)
        experiment_service = ExperimentService(settings, store, recording_service)
        app.state.services = Services(settings, store, recording_service, experiment_service,
                                      DesignService(store, recording_service),
                                      ProjectService(store))
        experiment_service.start()
        try:
            yield
        finally:
            experiment_service.stop()
            logger.removeHandler(handler)
            handler.close()

    app = FastAPI(
        title="CardioSignal", version=__version__, lifespan=lifespan,
        description="Local API of the CardioSignal research platform. Research and education "
                    "only. Not a medical device and not clinically validated.",
    )
    # The API has no login, so it must only answer to pages of this application: the host check
    # defeats DNS rebinding and the origin check defeats cross-site form posts.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "[::1]"])
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.origins), allow_methods=["*"],
                       allow_headers=["*"], expose_headers=["Content-Disposition"])

    @app.middleware("http")
    async def reject_foreign_origins(request: Request, call_next):  # type: ignore[no-untyped-def]
        origin = request.headers.get("origin")
        if (request.method not in ("GET", "HEAD", "OPTIONS") and origin is not None
                and origin not in settings.origins):
            return _problem(403, "forbidden_origin", "Requests from this origin are not allowed.")
        return await call_next(request)

    @app.exception_handler(EngineError)
    async def engine_error(_: Request, error: EngineError) -> JSONResponse:
        return _problem(422, error.code, str(error))

    @app.exception_handler(NotFoundError)
    async def not_found(_: Request, error: NotFoundError) -> JSONResponse:
        return _problem(404, "not_found", str(error))

    @app.exception_handler(ConflictError)
    async def conflict(_: Request, error: ConflictError) -> JSONResponse:
        return _problem(409, "conflict", str(error))

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_: Request, error: RequestValidationError) -> JSONResponse:
        return _problem(422, "invalid_request", _validation_message(error))

    @app.exception_handler(Exception)
    async def internal_error(request: Request, error: Exception) -> JSONResponse:
        # A programming error. It must be visible as one and not look like a missing backend.
        logging.getLogger("cardiosignal").error(
            "%s %s failed", request.method, request.url.path, exc_info=error)
        return _problem(500, "internal_error",
                        f"Internal error ({type(error).__name__}). This is a defect of "
                        "CardioSignal, not of your data. The details are in "
                        "experiments/logs/backend.log.")

    for router in (system.router, recordings.router, analysis.router, designs.router,
                   experiments.router):
        app.include_router(router, prefix="/api")
    if (settings.interface / "index.html").is_file():
        app.mount("/", Interface(directory=settings.interface, html=True), name="interface")
    return app


app = create_app()
