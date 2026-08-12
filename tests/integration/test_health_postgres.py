import os

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import get_settings
from app.database import dispose_engine, get_engine, get_session_factory
from app.main import create_app


@pytest.mark.integration
async def test_health_returns_ok_with_postgresql(monkeypatch: pytest.MonkeyPatch) -> None:
    database_url = os.getenv("TEST_DATABASE_URL")
    if database_url is None:
        pytest.skip("Defina TEST_DATABASE_URL para executar a integração com PostgreSQL.")

    dispose_engine()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
    get_settings.cache_clear()
    monkeypatch.setenv("DATABASE_URL", database_url)
    application = create_app()

    try:
        async with application.router.lifespan_context(application):
            transport = ASGITransport(app=application)
            async with AsyncClient(transport=transport, base_url="http://testserver") as client:
                response = await client.get("/health")
    finally:
        dispose_engine()
        get_settings.cache_clear()

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
