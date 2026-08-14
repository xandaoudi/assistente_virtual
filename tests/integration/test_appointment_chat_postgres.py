import os
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

import app.main as main_module
from app.assistant.service import AssistantService
from app.config import get_settings
from app.database import dispose_engine, get_engine, get_session_factory
from app.dependencies import get_assistant_service
from app.llm.base import LLMProvider, LLMRequest, LLMResponse, LLMToolCall
from app.models import INTERNAL_USER_ID, Appointment, AppointmentStatus, ToolCallStatus, User
from app.repositories import (
    AppointmentRepository,
    ConversationRepository,
    MessageRepository,
    ToolCallRepository,
    UserRepository,
)
from app.services import AppointmentService
from app.tools.appointments import AppointmentToolHandlers
from app.tools.executor import ToolExecutor
from app.tools.policy import ConversationContextValidator, PendingConfirmationStore, ToolPolicy
from app.tools.registry import ToolRegistry

PROJECT_ROOT = Path(__file__).resolve().parents[2]
APPOINTMENT_START = datetime(2026, 8, 20, tzinfo=ZoneInfo("America/Sao_Paulo"))


class AppointmentChatProvider(LLMProvider):
    def __init__(self) -> None:
        self.requests: list[LLMRequest] = []
        self._responses = [
            LLMResponse(text="Olá! Como posso ajudar?", provider="fake", model="fake-model"),
            LLMResponse(
                tool_call=LLMToolCall(
                    id="create-first-call",
                    name="create_appointment",
                    arguments={
                        "title": "Dentista",
                        "description": "Avaliação privada",
                        "location": "Consultório A",
                        "start_datetime": "2026-08-20T09:00:00-03:00",
                    },
                ),
                provider="fake",
                model="fake-model",
            ),
            LLMResponse(text="Criei o primeiro compromisso.", provider="fake", model="fake-model"),
            LLMResponse(
                tool_call=LLMToolCall(
                    id="create-second-call",
                    name="create_appointment",
                    arguments={
                        "title": "Dentista",
                        "start_datetime": "2026-08-21T09:00:00-03:00",
                    },
                ),
                provider="fake",
                model="fake-model",
            ),
            LLMResponse(text="Criei o segundo compromisso.", provider="fake", model="fake-model"),
            LLMResponse(
                tool_call=LLMToolCall(
                    id="list-call",
                    name="list_appointments",
                    arguments={
                        "start_datetime": "2026-08-20T00:00:00-03:00",
                        "end_datetime": "2026-08-22T00:00:00-03:00",
                    },
                ),
                provider="fake",
                model="fake-model",
            ),
            LLMResponse(text="Encontrei dois compromissos.", provider="fake", model="fake-model"),
            LLMResponse(
                tool_call=LLMToolCall(
                    id="cancel-call",
                    name="cancel_appointment",
                    arguments={"reference_title": "Dentista"},
                ),
                provider="fake",
                model="fake-model",
            ),
            LLMResponse(
                text="Cancelei o compromisso selecionado.", provider="fake", model="fake-model"
            ),
        ]

    async def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        return self._responses.pop(0)


def create_appointment_service(session: Session, provider: LLMProvider) -> AssistantService:
    conversation_repository = ConversationRepository(session)
    appointment_service = AppointmentService(AppointmentRepository(session))
    registry = ToolRegistry()
    return AssistantService(
        provider=provider,
        user_repository=UserRepository(session),
        conversation_repository=conversation_repository,
        message_repository=MessageRepository(session, context_message_limit=10),
        timezone="America/Sao_Paulo",
        context_message_limit=10,
        tool_registry=registry,
        tool_policy=ToolPolicy(
            registry=registry,
            context_validator=ConversationContextValidator(conversation_repository),
            pending_confirmations=PendingConfirmationStore(),
        ),
        tool_executor=ToolExecutor(
            registry, AppointmentToolHandlers(appointment_service).handlers()
        ),
        tool_call_repository=ToolCallRepository(session),
        appointment_service=appointment_service,
    )


@pytest.mark.integration
async def test_chat_endpoint_supports_safe_appointment_operations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = os.getenv("TEST_DATABASE_URL")
    if database_url is None:
        pytest.skip("Defina TEST_DATABASE_URL para executar a integração com PostgreSQL.")

    dispose_engine()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
    get_settings.cache_clear()
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setattr(
        main_module,
        "get_settings",
        lambda: SimpleNamespace(llm_provider=None, chat_message_max_length=4000),
    )
    command.upgrade(Config(str(PROJECT_ROOT / "alembic.ini")), "head")

    provider = AppointmentChatProvider()
    session = get_session_factory()()
    assistant_service = create_appointment_service(session, provider)
    application = main_module.create_app()
    application.dependency_overrides[get_assistant_service] = lambda: assistant_service
    request_ids: list[str] = []

    try:
        async with application.router.lifespan_context(application):
            transport = ASGITransport(app=application)
            async with AsyncClient(transport=transport, base_url="http://testserver") as client:

                async def send_message(payload: dict[str, str]) -> dict[str, object]:
                    request_id = str(uuid4())
                    request_ids.append(request_id)
                    response = await client.post(
                        "/api/v1/chat",
                        json=payload,
                        headers={"X-Request-ID": request_id},
                    )
                    assert response.status_code == 200
                    assert response.headers["X-Request-ID"] == request_id
                    return response.json()

                normal = await send_message({"message": "Olá"})
                conversation_id = normal["conversation_id"]
                first_creation = await send_message(
                    {"message": "Crie uma consulta.", "conversation_id": conversation_id}
                )
                second_creation = await send_message(
                    {"message": "Crie outra consulta.", "conversation_id": conversation_id}
                )
                listing = await send_message(
                    {"message": "Liste minhas consultas.", "conversation_id": conversation_id}
                )
                pending = await send_message(
                    {"message": "Cancele o dentista.", "conversation_id": conversation_id}
                )
                options = pending["options"]
                assert isinstance(options, list)
                selected_appointment_id = options[1]["appointment_id"]
                confirmed = await send_message(
                    {
                        "message": "confirmo",
                        "conversation_id": conversation_id,
                        "confirmation_id": pending["confirmation_id"],
                        "selected_appointment_id": selected_appointment_id,
                    }
                )
    finally:
        session.close()

    dispose_engine()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
    verification_session = get_session_factory()()
    try:
        appointments = AppointmentRepository(verification_session).list_for_user(
            INTERNAL_USER_ID,
            APPOINTMENT_START,
        )
        audits = ToolCallRepository(verification_session).list_for_conversation(
            UUID(conversation_id)
        )

        assert normal["status"] == "completed"
        assert first_creation["response"] == "Criei o primeiro compromisso."
        assert second_creation["response"] == "Criei o segundo compromisso."
        assert listing["response"] == "Encontrei dois compromissos."
        assert pending["status"] == "pending_confirmation"
        assert pending["conversation_id"] == conversation_id
        assert len(pending["options"]) == 2
        assert all(
            set(option) == {"appointment_id", "title", "start_datetime"}
            for option in pending["options"]
        )
        assert "Avaliação privada" not in str(pending)
        assert confirmed["response"] == "Cancelei o compromisso selecionado."
        assert [appointment.status for appointment in appointments] == [
            AppointmentStatus.SCHEDULED,
        ]
        cancelled = verification_session.get(Appointment, UUID(selected_appointment_id))
        assert cancelled is not None
        assert cancelled.status is AppointmentStatus.CANCELLED
        assert [audit.status for audit in audits] == [
            ToolCallStatus.ATTEMPTED,
            ToolCallStatus.SUCCESS,
            ToolCallStatus.ATTEMPTED,
            ToolCallStatus.SUCCESS,
            ToolCallStatus.ATTEMPTED,
            ToolCallStatus.SUCCESS,
            ToolCallStatus.PENDING_CONFIRMATION,
            ToolCallStatus.ATTEMPTED,
            ToolCallStatus.SUCCESS,
        ]
        assert [audit.request_id for audit in audits] == [
            request_ids[1],
            request_ids[1],
            request_ids[2],
            request_ids[2],
            request_ids[3],
            request_ids[3],
            request_ids[4],
            request_ids[5],
            request_ids[5],
        ]
        assert provider._responses == []
    finally:
        verification_session.execute(delete(User).where(User.id == INTERNAL_USER_ID))
        verification_session.commit()
        verification_session.close()
        dispose_engine()
        get_settings.cache_clear()
