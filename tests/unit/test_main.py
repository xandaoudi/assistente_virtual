import pytest
from httpx import ASGITransport, AsyncClient

from app.config import ConfigurationError, get_settings
from app.main import APP_NAME, APP_VERSION, create_app

VALID_DATABASE_URL = "postgresql+psycopg://app:password@localhost:5432/assistente_virtual"


@pytest.fixture(autouse=True)
def clear_settings_cache() -> None:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_create_app_has_expected_metadata_without_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)

    application = create_app()

    assert application.title == APP_NAME
    assert application.version == APP_VERSION


async def test_openapi_documentation_is_available_after_startup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    application = create_app()

    async with application.router.lifespan_context(application):
        transport = ASGITransport(app=application)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            response = await client.get("/openapi.json")

    assert response.status_code == 200
    openapi = response.json()
    assert openapi["info"] == {
        "title": APP_NAME,
        "description": "API do Assistente Virtual Pessoal.",
        "version": APP_VERSION,
    }
    assert "get" in openapi["paths"]["/health"]


async def test_startup_rejects_missing_required_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    application = create_app()

    with pytest.raises(ConfigurationError, match="Defina DATABASE_URL"):
        async with application.router.lifespan_context(application):
            pass
