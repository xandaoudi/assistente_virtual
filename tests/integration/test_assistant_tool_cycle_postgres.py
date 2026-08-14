import os
from datetime import datetime
from pathlib import Path
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete

from app.assistant.service import AssistantService
from app.config import get_settings
from app.database import dispose_engine, get_engine, get_session_factory
from app.llm.base import LLMProvider, LLMRequest, LLMResponse, LLMToolCall, LLMToolResultMessage
from app.models import (
    INTERNAL_USER_ID,
    Appointment,
    AppointmentStatus,
    MessageRole,
    ToolCallStatus,
    User,
)
from app.repositories import (
    AppointmentRepository,
    ConversationRepository,
    MessageRepository,
    RepositoryError,
    ToolCallRepository,
    UserRepository,
)
from app.services import AppointmentService
from app.tools import ToolConfirmationError
from app.tools.appointments import AppointmentToolHandlers
from app.tools.executor import ToolExecutor
from app.tools.policy import ConversationContextValidator, PendingConfirmationStore, ToolPolicy
from app.tools.registry import ToolRegistry
from app.tools.schemas import AppointmentData, CreateAppointmentArguments, FinancialSummaryResult

PROJECT_ROOT = Path(__file__).resolve().parents[2]
APPOINTMENT_START = datetime(2026, 8, 20, tzinfo=ZoneInfo("America/Sao_Paulo"))


class ToolCycleProvider(LLMProvider):
    def __init__(self) -> None:
        self.requests: list[LLMRequest] = []

    async def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        if len(self.requests) == 1:
            return LLMResponse(
                tool_call=LLMToolCall(
                    id="call-1",
                    name="financial_summary",
                    arguments={"start_datetime": "2026-08-01T00:00:00-03:00"},
                ),
                provider="fake",
                model="fake-model",
            )
        return LLMResponse(text="Voce gastou R$ 85,00.", provider="fake", model="fake-model")


class ConfirmationProvider(LLMProvider):
    def __init__(self) -> None:
        self.requests: list[LLMRequest] = []

    async def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        if len(self.requests) == 1:
            return LLMResponse(
                tool_call=LLMToolCall(
                    id="call-1",
                    name="cancel_appointment",
                    arguments={"appointment_id": "bb77cff2-579f-4e1b-b16e-a1688c9c4cac"},
                ),
                provider="fake",
                model="fake-model",
            )
        return LLMResponse(text="O compromisso foi cancelado.", provider="fake", model="fake-model")


class AppointmentAmbiguityProvider(LLMProvider):
    def __init__(self) -> None:
        self.requests: list[LLMRequest] = []

    async def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        if len(self.requests) == 1:
            return LLMResponse(
                tool_call=LLMToolCall(
                    id="call-1",
                    name="cancel_appointment",
                    arguments={"reference_title": "Dentista"},
                ),
                provider="fake",
                model="fake-model",
            )
        return LLMResponse(text="O compromisso foi cancelado.", provider="fake", model="fake-model")


class AppointmentCycleProvider(LLMProvider):
    def __init__(self, tool_call: LLMToolCall, final_response: str) -> None:
        self._tool_call = tool_call
        self._final_response = final_response
        self.requests: list[LLMRequest] = []

    async def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        if len(self.requests) == 1:
            return LLMResponse(tool_call=self._tool_call, provider="fake", model="fake-model")
        return LLMResponse(text=self._final_response, provider="fake", model="fake-model")


class FailingCommitAppointmentRepository(AppointmentRepository):
    def commit(self) -> None:
        self._session.rollback()
        raise RepositoryError("postgresql://app:secret@database")


def create_appointment_service(
    session,
    provider: LLMProvider,
    appointment_repository: AppointmentRepository | None = None,
) -> AssistantService:
    conversation_repository = ConversationRepository(session)
    registry = ToolRegistry()
    appointment_service = AppointmentService(
        appointment_repository or AppointmentRepository(session)
    )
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
        tool_executor=ToolExecutor(
            registry,
            AppointmentToolHandlers(appointment_service).handlers(),
        ),
        tool_call_repository=ToolCallRepository(session),
        appointment_service=appointment_service,
    )


@pytest.mark.integration
async def test_assistant_service_persists_the_complete_tool_cycle(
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
    command.upgrade(Config(str(PROJECT_ROOT / "alembic.ini")), "head")

    provider = ToolCycleProvider()
    session = get_session_factory()()
    try:
        conversation_repository = ConversationRepository(session)
        registry = ToolRegistry()
        service = AssistantService(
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
            tool_executor=ToolExecutor(
                registry,
                {
                    "financial_summary": lambda _: FinancialSummaryResult(
                        income_total="0.00",
                        expense_total="85.00",
                        balance="-85.00",
                    )
                },
            ),
            tool_call_repository=ToolCallRepository(session),
        )

        response = await service.receive_message("Quanto gastei?", request_id="request-id")
        conversation_id = response.conversation_id
    finally:
        session.close()

    dispose_engine()
    get_session_factory.cache_clear()
    get_engine.cache_clear()

    verification_session = get_session_factory()()
    try:
        persisted_conversation = ConversationRepository(verification_session).get_for_user(
            conversation_id,
            INTERNAL_USER_ID,
        )
        messages = MessageRepository(verification_session, context_message_limit=10).list_recent(
            conversation_id
        )
        audits = ToolCallRepository(verification_session).list_for_conversation(conversation_id)

        assert response.response == "Voce gastou R$ 85,00."
        assert persisted_conversation.id == conversation_id
        assert [message.role for message in messages] == [
            MessageRole.USER,
            MessageRole.TOOL,
            MessageRole.ASSISTANT,
        ]
        persisted_tool_result = LLMToolResultMessage.model_validate_json(messages[1].content)
        assert persisted_tool_result.result.status == "success"
        assert [record.status for record in audits] == [
            ToolCallStatus.ATTEMPTED,
            ToolCallStatus.SUCCESS,
        ]
        assert [record.request_id for record in audits] == ["request-id", "request-id"]
        assert [record.failure_classification for record in audits] == [None, None]
        assert provider.requests[1].tools == []
    finally:
        verification_session.execute(delete(User).where(User.id == INTERNAL_USER_ID))
        verification_session.commit()
        verification_session.close()
        dispose_engine()
        get_settings.cache_clear()


@pytest.mark.integration
async def test_assistant_service_persists_and_confirms_an_ambiguous_tool_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = os.getenv("TEST_DATABASE_URL")
    if database_url is None:
        pytest.skip("Define TEST_DATABASE_URL to run PostgreSQL integration tests.")

    dispose_engine()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
    get_settings.cache_clear()
    monkeypatch.setenv("DATABASE_URL", database_url)
    command.upgrade(Config(str(PROJECT_ROOT / "alembic.ini")), "head")

    provider = ConfirmationProvider()
    executed_calls: list[str] = []
    session = get_session_factory()()
    try:
        conversation_repository = ConversationRepository(session)
        registry = ToolRegistry()
        service = AssistantService(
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
                registry,
                {
                    "cancel_appointment": lambda _: (
                        executed_calls.append("cancel_appointment")
                        or AppointmentData(
                            appointment_id="appointment-1",
                            title="Consulta",
                            start_datetime="2026-08-14T09:00:00-03:00",
                        )
                    )
                },
            ),
            tool_call_repository=ToolCallRepository(session),
        )

        pending = await service.receive_message("Cancele a consulta", request_id="pending-id")
        assert pending.confirmation_id is not None
        assert executed_calls == []

        completed = await service.receive_message(
            "confirmo",
            conversation_id=pending.conversation_id,
            confirmation_id=pending.confirmation_id,
            request_id="confirmation-id",
        )
    finally:
        session.close()

    verification_session = get_session_factory()()
    try:
        audits = ToolCallRepository(verification_session).list_for_conversation(
            pending.conversation_id
        )

        assert completed.response == "O compromisso foi cancelado."
        assert executed_calls == ["cancel_appointment"]
        assert [audit.status for audit in audits] == [
            ToolCallStatus.PENDING_CONFIRMATION,
            ToolCallStatus.ATTEMPTED,
            ToolCallStatus.SUCCESS,
        ]
        assert [audit.request_id for audit in audits] == [
            "pending-id",
            "confirmation-id",
            "confirmation-id",
        ]
    finally:
        verification_session.execute(delete(User).where(User.id == INTERNAL_USER_ID))
        verification_session.commit()
        verification_session.close()
        dispose_engine()
        get_settings.cache_clear()


@pytest.mark.integration
async def test_assistant_requires_a_valid_selection_before_cancelling_an_ambiguous_appointment(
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
    command.upgrade(Config(str(PROJECT_ROOT / "alembic.ini")), "head")

    provider = AppointmentAmbiguityProvider()
    session = get_session_factory()()
    try:
        session.add(User(id=INTERNAL_USER_ID, name="Usuário interno"))
        session.commit()
        appointment_service = AppointmentService(AppointmentRepository(session))
        first = appointment_service.create_appointment(
            INTERNAL_USER_ID,
            CreateAppointmentArguments(
                title="Dentista", start_datetime="2026-08-20T15:00:00-03:00"
            ),
        )
        second = appointment_service.create_appointment(
            INTERNAL_USER_ID,
            CreateAppointmentArguments(
                title="Dentista", start_datetime="2026-08-21T15:00:00-03:00"
            ),
        )
        conversation_repository = ConversationRepository(session)
        registry = ToolRegistry()
        service = AssistantService(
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
                registry,
                AppointmentToolHandlers(appointment_service).handlers(),
            ),
            tool_call_repository=ToolCallRepository(session),
            appointment_service=appointment_service,
        )

        pending = await service.receive_message("Cancele o dentista", request_id="pending-id")

        assert pending.status == "pending_confirmation"
        assert [option.appointment_id for option in pending.confirmation_options] == [
            first.appointment_id,
            second.appointment_id,
        ]
        with pytest.raises(ToolConfirmationError):
            await service.receive_message(
                "confirmo",
                conversation_id=pending.conversation_id,
                confirmation_id=pending.confirmation_id,
                selected_appointment_id=uuid4(),
                request_id="rejected-id",
            )
        assert (
            session.get(Appointment, UUID(first.appointment_id)).status
            is AppointmentStatus.SCHEDULED
        )
        assert (
            session.get(Appointment, UUID(second.appointment_id)).status
            is AppointmentStatus.SCHEDULED
        )

        completed = await service.receive_message(
            "confirmar",
            conversation_id=pending.conversation_id,
            confirmation_id=pending.confirmation_id,
            selected_appointment_id=UUID(second.appointment_id),
            request_id="confirmation-id",
        )

        audits = ToolCallRepository(session).list_for_conversation(pending.conversation_id)
        assert completed.response == "O compromisso foi cancelado."
        assert (
            session.get(Appointment, UUID(first.appointment_id)).status
            is AppointmentStatus.SCHEDULED
        )
        assert (
            session.get(Appointment, UUID(second.appointment_id)).status
            is AppointmentStatus.CANCELLED
        )
        assert [audit.status for audit in audits] == [
            ToolCallStatus.PENDING_CONFIRMATION,
            ToolCallStatus.REJECTED,
            ToolCallStatus.ATTEMPTED,
            ToolCallStatus.SUCCESS,
        ]
        assert audits[0].arguments == {}
        assert audits[2].arguments == {"appointment_id": second.appointment_id}
        assert audits[3].result == {
            "status": "success",
            "result": {"data": {"appointment_id": second.appointment_id}},
        }
    finally:
        session.rollback()
        session.execute(delete(User).where(User.id == INTERNAL_USER_ID))
        session.commit()
        session.close()
        dispose_engine()
        get_settings.cache_clear()


@pytest.mark.integration
async def test_assistant_core_persists_create_and_list_appointment_tool_cycles(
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
    command.upgrade(Config(str(PROJECT_ROOT / "alembic.ini")), "head")

    create_provider = AppointmentCycleProvider(
        LLMToolCall(
            id="create-call",
            name="create_appointment",
            arguments={
                "title": "Consulta",
                "start_datetime": "2026-08-20T15:00:00-03:00",
            },
        ),
        "Criei o compromisso.",
    )
    list_provider = AppointmentCycleProvider(
        LLMToolCall(
            id="list-call",
            name="list_appointments",
            arguments={
                "start_datetime": "2026-08-20T00:00:00-03:00",
                "end_datetime": "2026-08-21T00:00:00-03:00",
            },
        ),
        "Encontrei um compromisso.",
    )
    session = get_session_factory()()
    try:
        created = await create_appointment_service(session, create_provider).receive_message(
            "Crie uma consulta.", request_id="create-request-id"
        )
        listed = await create_appointment_service(session, list_provider).receive_message(
            "Quais compromissos tenho?", request_id="list-request-id"
        )
    finally:
        session.close()

    dispose_engine()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
    verification_session = get_session_factory()()
    try:
        appointment_repository = AppointmentRepository(verification_session)
        appointments = appointment_repository.list_for_user(
            INTERNAL_USER_ID,
            APPOINTMENT_START,
        )
        created_messages = MessageRepository(
            verification_session, context_message_limit=10
        ).list_recent(created.conversation_id)
        listed_messages = MessageRepository(
            verification_session, context_message_limit=10
        ).list_recent(listed.conversation_id)
        created_audits = ToolCallRepository(verification_session).list_for_conversation(
            created.conversation_id
        )
        listed_audits = ToolCallRepository(verification_session).list_for_conversation(
            listed.conversation_id
        )

        assert created.response == "Criei o compromisso."
        assert listed.response == "Encontrei um compromisso."
        assert [appointment.title for appointment in appointments] == ["Consulta"]
        assert [message.role for message in created_messages] == [
            MessageRole.USER,
            MessageRole.TOOL,
            MessageRole.ASSISTANT,
        ]
        assert [message.role for message in listed_messages] == [
            MessageRole.USER,
            MessageRole.TOOL,
            MessageRole.ASSISTANT,
        ]
        assert (
            LLMToolResultMessage.model_validate_json(created_messages[1].content).result.status
            == "success"
        )
        assert (
            LLMToolResultMessage.model_validate_json(listed_messages[1].content).result.status
            == "success"
        )
        assert [audit.status for audit in created_audits] == [
            ToolCallStatus.ATTEMPTED,
            ToolCallStatus.SUCCESS,
        ]
        assert [audit.status for audit in listed_audits] == [
            ToolCallStatus.ATTEMPTED,
            ToolCallStatus.SUCCESS,
        ]
        assert [audit.request_id for audit in created_audits] == [
            "create-request-id",
            "create-request-id",
        ]
        assert [audit.request_id for audit in listed_audits] == [
            "list-request-id",
            "list-request-id",
        ]
        assert all(audit.user_id == INTERNAL_USER_ID for audit in created_audits + listed_audits)
        assert all(audit.conversation_id == created.conversation_id for audit in created_audits)
        assert all(audit.conversation_id == listed.conversation_id for audit in listed_audits)
        assert all(audit.duration_ms >= 0 for audit in created_audits + listed_audits)
        assert created_audits[-1].result["result"]["data"] == {
            "appointment_id": str(appointments[0].id)
        }
        assert listed_audits[-1].result["result"]["data"] == {"item_count": 1}
        assert len(create_provider.requests) == 2
        assert len(list_provider.requests) == 2
        assert create_provider.requests[1].tools == []
        assert list_provider.requests[1].tools == []
    finally:
        verification_session.execute(delete(User).where(User.id == INTERNAL_USER_ID))
        verification_session.commit()
        verification_session.close()
        dispose_engine()
        get_settings.cache_clear()


@pytest.mark.integration
async def test_assistant_core_persists_an_appointment_tool_failure_without_partial_creation(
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
    command.upgrade(Config(str(PROJECT_ROOT / "alembic.ini")), "head")

    provider = AppointmentCycleProvider(
        LLMToolCall(
            id="create-call",
            name="create_appointment",
            arguments={
                "title": "Consulta privada",
                "start_datetime": "2026-08-20T15:00:00-03:00",
            },
        ),
        "Não foi possível criar o compromisso.",
    )
    session = get_session_factory()()
    try:
        response = await create_appointment_service(
            session,
            provider,
            appointment_repository=FailingCommitAppointmentRepository(session),
        ).receive_message("Crie uma consulta.", request_id="failed-create-request-id")
    finally:
        session.close()

    dispose_engine()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
    verification_session = get_session_factory()()
    try:
        audits = ToolCallRepository(verification_session).list_for_conversation(
            response.conversation_id
        )
        messages = MessageRepository(verification_session, context_message_limit=10).list_recent(
            response.conversation_id
        )
        appointments = AppointmentRepository(verification_session).list_for_user(
            INTERNAL_USER_ID,
            APPOINTMENT_START,
        )

        assert response.response == "Não foi possível criar o compromisso."
        assert [audit.status for audit in audits] == [
            ToolCallStatus.ATTEMPTED,
            ToolCallStatus.ERROR,
        ]
        assert [audit.request_id for audit in audits] == [
            "failed-create-request-id",
            "failed-create-request-id",
        ]
        assert audits[-1].failure_classification == "transient"
        assert [message.role for message in messages] == [
            MessageRole.USER,
            MessageRole.TOOL,
            MessageRole.ASSISTANT,
        ]
        assert (
            LLMToolResultMessage.model_validate_json(messages[1].content).result.status == "error"
        )
        assert appointments == []
        assert len(provider.requests) == 2
        assert provider.requests[1].tools == []
    finally:
        verification_session.execute(delete(User).where(User.id == INTERNAL_USER_ID))
        verification_session.commit()
        verification_session.close()
        dispose_engine()
        get_settings.cache_clear()
