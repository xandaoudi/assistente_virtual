from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.assistant.service import AssistantResponse
from app.config import get_settings
from app.dependencies import get_assistant_service
from app.llm.base import LLMRateLimitError, LLMTimeoutError, LLMUnavailableError
from app.main import create_app
from app.repositories import ConversationNotFoundError

VALID_DATABASE_URL = "postgresql+psycopg://app:password@localhost:5432/assistente_virtual"


class FakeAssistantService:
    def __init__(self, response: AssistantResponse | Exception) -> None:
        self.response = response
        self.calls: list[tuple[str, UUID | None, str | None]] = []

    async def receive_message(
        self,
        message: str,
        conversation_id: UUID | None = None,
        request_id: str | None = None,
    ) -> AssistantResponse:
        self.calls.append((message, conversation_id, request_id))
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


@pytest.fixture(autouse=True)
def clear_settings_cache() -> None:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def create_response(conversation_id: UUID | None = None) -> AssistantResponse:
    return AssistantResponse(
        conversation_id=conversation_id or uuid4(),
        response="Olá! Como posso ajudar?",
        provider="fake",
        model="fake-model",
    )


def create_application(monkeypatch: pytest.MonkeyPatch, service: FakeAssistantService):
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    application = create_app()
    application.dependency_overrides[get_assistant_service] = lambda: service
    return application


async def test_chat_returns_a_new_conversation_response(monkeypatch: pytest.MonkeyPatch) -> None:
    response = create_response()
    service = FakeAssistantService(response)
    application = create_application(monkeypatch, service)

    async with application.router.lifespan_context(application):
        transport = ASGITransport(app=application)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            result = await client.post("/api/v1/chat", json={"message": "  Olá  "})

    assert result.status_code == 200
    assert result.json() == {
        "conversation_id": str(response.conversation_id),
        "response": "Olá! Como posso ajudar?",
    }
    assert service.calls[0][:2] == ("Olá", None)
    assert result.headers["X-Request-ID"] == service.calls[0][2]
    UUID(result.headers["X-Request-ID"])


async def test_chat_continues_an_existing_conversation(monkeypatch: pytest.MonkeyPatch) -> None:
    conversation_id = uuid4()
    service = FakeAssistantService(create_response(conversation_id))
    application = create_application(monkeypatch, service)

    async with application.router.lifespan_context(application):
        transport = ASGITransport(app=application)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            result = await client.post(
                "/api/v1/chat",
                json={"message": "Continue", "conversation_id": str(conversation_id)},
                headers={"X-Request-ID": str(uuid4())},
            )

    assert result.status_code == 200
    assert result.json()["conversation_id"] == str(conversation_id)
    assert service.calls[0][:2] == ("Continue", conversation_id)
    assert result.headers["X-Request-ID"] == service.calls[0][2]


@pytest.mark.parametrize("payload", [{"message": " "}, {"message": 12}, {}])
async def test_chat_rejects_invalid_requests(
    monkeypatch: pytest.MonkeyPatch,
    payload: dict[str, object],
) -> None:
    service = FakeAssistantService(create_response())
    application = create_application(monkeypatch, service)

    async with application.router.lifespan_context(application):
        transport = ASGITransport(app=application)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            result = await client.post("/api/v1/chat", json=payload)

    assert result.status_code == 422
    assert result.json() == {"detail": "Requisição inválida."}
    assert service.calls == []


async def test_chat_rejects_message_above_configured_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHAT_MESSAGE_MAX_LENGTH", "5")
    service = FakeAssistantService(create_response())
    application = create_application(monkeypatch, service)

    async with application.router.lifespan_context(application):
        transport = ASGITransport(app=application)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            result = await client.post("/api/v1/chat", json={"message": "123456"})

    assert result.status_code == 422
    assert result.json() == {"detail": "A mensagem excede o limite permitido."}
    assert service.calls == []


@pytest.mark.parametrize(
    ("error", "expected_status"),
    [
        (ConversationNotFoundError("conversation-id"), 404),
        (LLMRateLimitError("api-key"), 429),
        (LLMUnavailableError("api-key"), 503),
        (LLMTimeoutError("api-key"), 504),
        (RuntimeError("api-key prompt-interno"), 500),
    ],
)
async def test_chat_maps_failures_without_exposing_internal_details(
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    expected_status: int,
) -> None:
    application = create_application(monkeypatch, FakeAssistantService(error))

    async with application.router.lifespan_context(application):
        transport = ASGITransport(app=application, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            result = await client.post("/api/v1/chat", json={"message": "Olá"})

    assert result.status_code == expected_status
    assert "api-key" not in result.text
    assert "prompt-interno" not in result.text


async def test_chat_is_documented_in_openapi(monkeypatch: pytest.MonkeyPatch) -> None:
    application = create_application(monkeypatch, FakeAssistantService(create_response()))

    async with application.router.lifespan_context(application):
        transport = ASGITransport(app=application)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            result = await client.get("/openapi.json")

    assert result.status_code == 200
    operation = result.json()["paths"]["/api/v1/chat"]["post"]
    assert operation["tags"] == ["chat"]
    assert operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/ChatResponse"
    )
