from __future__ import annotations

import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from loguru import logger

from backend.api.auth import router as auth_router
from backend.api.documents import router as documents_router
from backend.api.knowledge_base import router as kb_router
from backend.api.sessions import router as sessions_router
from backend.api.stats import router as stats_router
from backend.api.voice import router as voice_router
from backend.config import get_settings
from backend.database import Base, engine
from backend.utils.logger import setup_logger


def create_app() -> FastAPI:
    settings = get_settings()
    setup_logger()

    app = FastAPI(title=settings.app_name, version=settings.app_version)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()] or ["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        started_at = time.time()
        try:
            response = await call_next(request)
            elapsed_ms = int((time.time() - started_at) * 1000)
            logger.info(
                "{} {} status={} cost={}ms",
                request.method,
                request.url.path,
                response.status_code,
                elapsed_ms,
            )
            return response
        except Exception:
            elapsed_ms = int((time.time() - started_at) * 1000)
            logger.exception("{} {} failed cost={}ms", request.method, request.url.path, elapsed_ms)
            raise

    @app.exception_handler(HTTPException)
    async def http_exception_handler(_: Request, exc: HTTPException):
        if isinstance(exc.detail, dict) and {"code", "message"}.issubset(exc.detail.keys()):
            content = {
                "code": exc.detail.get("code"),
                "message": exc.detail.get("message"),
                "detail": exc.detail.get("detail"),
            }
        else:
            content = {
                "code": f"http_{exc.status_code}",
                "message": str(exc.detail),
                "detail": exc.detail,
            }

        return JSONResponse(
            status_code=exc.status_code,
            content=content,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(_: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={
                "code": "validation_error",
                "message": "Request validation failed",
                "detail": exc.errors(),
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_: Request, exc: Exception):
        logger.exception("Unhandled exception: {}", str(exc))
        return JSONResponse(
            status_code=500,
            content={
                "code": "internal_error",
                "message": "Internal server error",
                "detail": str(exc),
            },
        )

    @app.on_event("startup")
    def on_startup() -> None:
        Base.metadata.create_all(bind=engine)
        files_dir = Path(get_settings().files_dir)
        files_dir.mkdir(parents=True, exist_ok=True)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(auth_router)
    app.include_router(kb_router)
    app.include_router(documents_router)
    app.include_router(sessions_router)
    app.include_router(voice_router)
    app.include_router(stats_router)

    return app


app = create_app()
