from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.config import get_settings
from app.database import check_database_connection, dispose_engine
from app.schemas.health import HealthResponse

APP_NAME = "Assistente Virtual Pessoal"
APP_VERSION = "0.1.0"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    get_settings()
    try:
        yield
    finally:
        dispose_engine()


def create_app() -> FastAPI:
    application = FastAPI(
        title=APP_NAME,
        version=APP_VERSION,
        description="API do Assistente Virtual Pessoal.",
        lifespan=lifespan,
    )
    application.add_api_route(
        "/health",
        health_check,
        methods=["GET"],
        response_model=HealthResponse,
        responses={503: {"description": "Banco de dados indisponível."}},
        tags=["health"],
    )
    return application


def health_check() -> HealthResponse | JSONResponse:
    try:
        check_database_connection()
    except SQLAlchemyError:
        return JSONResponse(status_code=503, content={"status": "unavailable"})

    return HealthResponse(status="ok")


app = create_app()
