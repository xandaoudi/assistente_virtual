from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.assistant.service import AssistantResponse
from app.config import get_settings
from app.dependencies import get_assistant_service
from app.llm.base import LLMRateLimitError, LLMTimeoutError, LLMUnavailableError
from app.main import create_app
from app.repositories import ConversationNotFoundError, RepositoryError
from app.tools import ToolConfirmationError, ToolExecutionRejectedError, ToolPolicyError
from app.tools.schemas import AppointmentData

VALID_DATABASE_URL = "postgresql+psycopg://app:password@localhost:5432/assistente_virtual"


class FakeAssistantService:
    def __init__(self, response: AssistantResponse | Exception) -> None:
        self.response = response
        self.calls: list[tuple[str, UUID | None, str | None, UUID | None, UUID | None]] = []

    async def receive_message(
        self,
        message: str,
        conversation_id: UUID | None = None,
        request_id: str | None = None,
        confirmation_id: UUID | None = None,
        selected_appointment_id: UUID | None = None,
    ) -> AssistantResponse:
        self.calls.append(
            (message, conversation_id, request_id, confirmation_id, selected_appointment_id)
        )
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
        "status": "completed",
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


async def test_chat_returns_a_pending_confirmation_with_a_safe_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conversation_id = uuid4()
    confirmation_id = uuid4()
    service = FakeAssistantService(
        AssistantResponse(
            conversation_id=conversation_id,
            response="Confirme a ação pendente para continuar.",
            status="pending_confirmation",
            confirmation_id=confirmation_id,
            provider="fake",
            model="fake-model",
            confirmation_options=[
                AppointmentData(
                    appointment_id="bb77cff2-579f-4e1b-b16e-a1688c9c4cac",
                    title="Consulta",
                    start_datetime="2026-08-20T15:00:00-03:00",
                )
            ],
        )
    )
    application = create_application(monkeypatch, service)

    async with application.router.lifespan_context(application):
        transport = ASGITransport(app=application)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            result = await client.post("/api/v1/chat", json={"message": "Cancelar"})

    assert result.status_code == 200
    assert result.json() == {
        "status": "pending_confirmation",
        "conversation_id": str(conversation_id),
        "confirmation_id": str(confirmation_id),
        "response": "Confirme a ação pendente para continuar.",
        "options": [
            {
                "appointment_id": "bb77cff2-579f-4e1b-b16e-a1688c9c4cac",
                "title": "Consulta",
                "start_datetime": "2026-08-20T15:00:00-03:00",
            }
        ],
    }


async def test_chat_accepts_a_confirmation_in_its_conversation_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conversation_id = uuid4()
    confirmation_id = uuid4()
    service = FakeAssistantService(create_response(conversation_id))
    application = create_application(monkeypatch, service)

    async with application.router.lifespan_context(application):
        transport = ASGITransport(app=application)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            result = await client.post(
                "/api/v1/chat",
                json={
                    "message": "confirmo",
                    "conversation_id": str(conversation_id),
                    "confirmation_id": str(confirmation_id),
                    "selected_appointment_id": str(uuid4()),
                },
            )

    assert result.status_code == 200
    assert service.calls[0][0] == "confirmo"
    assert service.calls[0][1] == conversation_id
    assert service.calls[0][3] == confirmation_id
    assert service.calls[0][4] is not None


async def test_chat_rejects_an_invalid_confirmation_without_internal_details(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conversation_id = uuid4()
    application = create_application(
        monkeypatch,
        FakeAssistantService(ToolConfirmationError("invalid_confirmation_id")),
    )

    async with application.router.lifespan_context(application):
        transport = ASGITransport(app=application, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            result = await client.post(
                "/api/v1/chat",
                json={
                    "message": "confirmo",
                    "conversation_id": str(conversation_id),
                    "confirmation_id": str(uuid4()),
                },
            )

    assert result.status_code == 409
    assert "invalid_confirmation_id" not in result.text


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
        (ToolPolicyError("invalid_tool_arguments"), 422),
        (ToolExecutionRejectedError("tool_unavailable"), 422),
        (RepositoryError("postgresql://app:secret@database"), 500),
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
    schema = operation["responses"]["200"]["content"]["application/json"]["schema"]
    references = {entry["$ref"] for entry in schema["anyOf"]}
    assert any(reference.endswith("/ChatResponse") for reference in references)
    assert any(reference.endswith("/ChatConfirmationResponse") for reference in references)
    schemas = result.json()["components"]["schemas"]
    assert "selected_appointment_id" in schemas["ChatRequest"]["properties"]
    options = schemas["ChatConfirmationResponse"]["properties"]["options"]
    assert options["items"]["$ref"].endswith("/AppointmentData")
    assert (
        operation["responses"]["500"]["description"] == "Não foi possível processar a solicitação."
    )
