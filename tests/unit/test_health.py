from unittest.mock import Mock

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import OperationalError

import app.main as main
from app.config import get_settings
from app.database import dispose_engine, get_engine, get_session_factory

VALID_DATABASE_URL = "postgresql+psycopg://app:password@localhost:5432/assistente_virtual"


@pytest.fixture(autouse=True)
def clear_application_caches() -> None:
    dispose_engine()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
    get_settings.cache_clear()
    yield
    dispose_engine()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
    get_settings.cache_clear()


async def test_health_returns_ok_when_database_is_available(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    database_check = Mock()
    monkeypatch.setattr(main, "check_database_connection", database_check)
    application = main.create_app()

    async with application.router.lifespan_context(application):
        transport = ASGITransport(app=application)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    database_check.assert_called_once_with()


async def test_health_returns_service_unavailable_without_connection_details(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)

    def unavailable_database() -> None:
        raise OperationalError(
            "SELECT 1",
            {},
            ConnectionError("postgresql://app:password@database:5432/assistente_virtual"),
        )

    monkeypatch.setattr(main, "check_database_connection", unavailable_database)
    application = main.create_app()

    async with application.router.lifespan_context(application):
        transport = ASGITransport(app=application)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            response = await client.get("/health")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}
    assert "password" not in response.text
