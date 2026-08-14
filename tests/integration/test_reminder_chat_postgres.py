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
from app.llm.base import LLMProvider, LLMRequest, LLMResponse, LLMToolCall, LLMToolResultMessage
from app.models import INTERNAL_USER_ID, MessageRole, ReminderStatus, ToolCallStatus, User
from app.repositories import (
    ConversationRepository,
    MessageRepository,
    ReminderRepository,
    ToolCallRepository,
    UserRepository,
)
from app.services import ReminderService
from app.tools.executor import ToolExecutor
from app.tools.policy import ConversationContextValidator, ToolPolicy
from app.tools.registry import ToolRegistry
from app.tools.reminders import ReminderToolHandlers

PROJECT_ROOT = Path(__file__).resolve().parents[2]
START_AT = datetime(2026, 8, 20, tzinfo=ZoneInfo("America/Sao_Paulo"))


class ReminderChatProvider(LLMProvider):
    def __init__(self) -> None:
        self.requests: list[LLMRequest] = []
        self._responses = [
            LLMResponse(
                tool_call=LLMToolCall(
                    id="create-reminder-call",
                    name="create_reminder",
                    arguments={
                        "title": "Ligar para João",
                        "description": "Informação privada",
                        "scheduled_at": "2026-08-20T08:00:00-03:00",
                    },
                ),
                provider="fake",
                model="fake-model",
            ),
            LLMResponse(text="Lembrete criado.", provider="fake", model="fake-model"),
            LLMResponse(
                tool_call=LLMToolCall(
                    id="list-reminders-call",
                    name="list_reminders",
                    arguments={
                        "start_datetime": "2026-08-20T00:00:00-03:00",
                        "end_datetime": "2026-08-21T00:00:00-03:00",
                    },
                ),
                provider="fake",
                model="fake-model",
            ),
            LLMResponse(text="Encontrei um lembrete.", provider="fake", model="fake-model"),
            LLMResponse(
                tool_call=LLMToolCall(
                    id="cancel-reminder-call",
                    name="cancel_reminder",
                    arguments={"reminder_id": str(uuid4())},
                ),
                provider="fake",
                model="fake-model",
            ),
            LLMResponse(
                text="O cancelamento de lembretes ainda não está disponível.",
                provider="fake",
                model="fake-model",
            ),
        ]

    async def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        return self._responses.pop(0)


def create_reminder_service(session: Session, provider: LLMProvider) -> AssistantService:
    conversation_repository = ConversationRepository(session)
    registry = ToolRegistry()
    handlers = ReminderToolHandlers(ReminderService(ReminderRepository(session))).handlers()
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
        ),
        tool_executor=ToolExecutor(registry, handlers),
        tool_call_repository=ToolCallRepository(session),
    )


@pytest.mark.integration
async def test_chat_endpoint_persists_reminder_tools_and_sanitized_audits(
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

    provider = ReminderChatProvider()
    session = get_session_factory()()
    assistant_service = create_reminder_service(session, provider)
    application = main_module.create_app()
    application.dependency_overrides[get_assistant_service] = lambda: assistant_service
    request_ids: list[str] = []

    try:
        async with application.router.lifespan_context(application):
            transport = ASGITransport(app=application)
            async with AsyncClient(transport=transport, base_url="http://testserver") as client:

                async def send_message(message: str, conversation_id: str | None = None):
                    request_id = str(uuid4())
                    request_ids.append(request_id)
                    payload: dict[str, str] = {"message": message}
                    if conversation_id is not None:
                        payload["conversation_id"] = conversation_id
                    response = await client.post(
                        "/api/v1/chat",
                        json=payload,
                        headers={"X-Request-ID": request_id},
                    )
                    assert response.status_code == 200
                    assert response.headers["X-Request-ID"] == request_id
                    return response.json()

                created = await send_message("Crie um lembrete.")
                conversation_id = created["conversation_id"]
                listed = await send_message("Liste meus lembretes.", conversation_id)
                unavailable = await send_message("Cancele o lembrete.", conversation_id)
    finally:
        session.close()

    dispose_engine()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
    verification_session = get_session_factory()()
    try:
        reminders = ReminderRepository(verification_session).list_for_user(
            INTERNAL_USER_ID,
            START_AT,
        )
        messages = MessageRepository(verification_session, context_message_limit=20).list_recent(
            UUID(conversation_id)
        )
        audits = ToolCallRepository(verification_session).list_for_conversation(
            UUID(conversation_id)
        )

        assert created["response"] == "Lembrete criado."
        assert listed["response"] == "Encontrei um lembrete."
        assert unavailable["response"] == "O cancelamento de lembretes ainda não está disponível."
        assert [reminder.status for reminder in reminders] == [ReminderStatus.PENDING]
        assert reminders[0].title == "Ligar para João"
        assert reminders[0].description == "Informação privada"
        assert [message.role for message in messages] == [
            MessageRole.USER,
            MessageRole.TOOL,
            MessageRole.ASSISTANT,
            MessageRole.USER,
            MessageRole.TOOL,
            MessageRole.ASSISTANT,
            MessageRole.USER,
            MessageRole.TOOL,
            MessageRole.ASSISTANT,
        ]
        tool_results = [
            LLMToolResultMessage.model_validate_json(messages[index].content).result
            for index in (1, 4, 7)
        ]
        assert [result.status for result in tool_results] == ["success", "success", "error"]
        assert [audit.tool_name for audit in audits] == [
            "create_reminder",
            "create_reminder",
            "list_reminders",
            "list_reminders",
            "cancel_reminder",
            "cancel_reminder",
        ]
        assert [audit.status for audit in audits] == [
            ToolCallStatus.ATTEMPTED,
            ToolCallStatus.SUCCESS,
            ToolCallStatus.ATTEMPTED,
            ToolCallStatus.SUCCESS,
            ToolCallStatus.ATTEMPTED,
            ToolCallStatus.ERROR,
        ]
        assert [audit.request_id for audit in audits] == [
            request_ids[0],
            request_ids[0],
            request_ids[1],
            request_ids[1],
            request_ids[2],
            request_ids[2],
        ]
        assert audits[1].result == {
            "status": "success",
            "result": {"data": {"reminder_id": str(reminders[0].id)}},
        }
        assert audits[3].result == {"status": "success", "result": {"data": {"item_count": 1}}}
        assert audits[-1].failure_classification == "permanent"
        assert "Informação privada" not in str(audits)
        assert provider._responses == []
    finally:
        verification_session.execute(delete(User).where(User.id == INTERNAL_USER_ID))
        verification_session.commit()
        verification_session.close()
        dispose_engine()
        get_settings.cache_clear()
