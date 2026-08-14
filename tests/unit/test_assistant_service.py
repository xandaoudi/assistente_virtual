from datetime import datetime
from unittest.mock import MagicMock, call
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from app.assistant.service import AssistantService
from app.llm.base import (
    LLMMessage,
    LLMProvider,
    LLMRequest,
    LLMResponse,
    LLMToolCall,
    LLMToolResultMessage,
    LLMUnavailableError,
    LLMUsage,
)
from app.models import Conversation, Message, MessageRole, ToolCallStatus, User
from app.repositories import ConversationNotFoundError
from app.services import (
    AppointmentReferenceResolution,
    AppointmentResolutionStatus,
    AppointmentService,
)
from app.tools.executor import ToolExecutor, ToolTransientError
from app.tools.policy import PendingConfirmationStore, ToolConfirmationError, ToolPolicy
from app.tools.registry import ToolRegistry
from app.tools.schemas import AppointmentData, FinancialSummaryResult, ReminderData


class FakeLLMProvider(LLMProvider):
    def __init__(self, response: LLMResponse | Exception) -> None:
        self._response = response
        self.requests: list[LLMRequest] = []

    async def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        if isinstance(self._response, Exception):
            raise self._response
        return self._response


class SequencedLLMProvider(LLMProvider):
    def __init__(self, responses: list[LLMResponse]) -> None:
        self._responses = iter(responses)
        self.requests: list[LLMRequest] = []

    async def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        return next(self._responses)


def create_service(
    provider: LLMProvider,
    user_repository: MagicMock | None = None,
    conversation_repository: MagicMock | None = None,
    message_repository: MagicMock | None = None,
) -> tuple[AssistantService, MagicMock, MagicMock, MagicMock, Conversation]:
    user = User(id=uuid4(), name="Usuário interno")
    conversation = Conversation(id=uuid4(), user_id=user.id)
    user_message = Message(conversation_id=conversation.id, role=MessageRole.USER, content="Olá")
    assistant_message = Message(
        conversation_id=conversation.id,
        role=MessageRole.ASSISTANT,
        content="Resposta",
    )
    users = user_repository or MagicMock()
    conversations = conversation_repository or MagicMock()
    messages = message_repository or MagicMock()
    users.get_or_create_internal_user.return_value = user
    conversations.create.return_value = conversation
    conversations.get_for_user.return_value = conversation
    messages.create.side_effect = [user_message, assistant_message]
    messages.list_recent.return_value = [user_message]
    service = AssistantService(
        provider=provider,
        user_repository=users,
        conversation_repository=conversations,
        message_repository=messages,
        timezone="America/Sao_Paulo",
        context_message_limit=20,
        clock=lambda: datetime(2026, 8, 13, 9, 0, tzinfo=ZoneInfo("America/Sao_Paulo")),
        request_id_factory=lambda: "request-id",
    )
    return service, users, conversations, messages, conversation


async def test_receive_message_creates_conversation_persists_messages_and_returns_metadata() -> (
    None
):
    provider = FakeLLMProvider(
        LLMResponse(
            text="Resposta",
            provider="fake",
            model="fake-model",
            request_id="request-1",
            usage=LLMUsage(input_tokens=2, output_tokens=3, total_tokens=5),
        )
    )
    service, users, conversations, messages, conversation = create_service(provider)

    response = await service.receive_message("  Olá  ")

    assert response.conversation_id == conversation.id
    assert response.response == "Resposta"
    assert response.provider == "fake"
    assert response.model == "fake-model"
    assert response.request_id == "request-id"
    assert response.provider_request_id == "request-1"
    assert response.usage == LLMUsage(input_tokens=2, output_tokens=3, total_tokens=5)
    users.get_or_create_internal_user.assert_called_once_with()
    conversations.create.assert_called_once_with(conversation.user_id)
    conversations.get_for_user.assert_not_called()
    assert messages.create.call_args_list == [
        call(conversation.id, MessageRole.USER, "Olá"),
        call(conversation.id, MessageRole.ASSISTANT, "Resposta"),
    ]
    assert messages.commit.call_count == 2
    assert provider.requests[0].messages == [LLMMessage(role="user", content="Olá")]


async def test_receive_message_continues_an_existing_conversation() -> None:
    provider = FakeLLMProvider(LLMResponse(text="Resposta", provider="fake", model="fake-model"))
    service, _, conversations, _, conversation = create_service(provider)

    response = await service.receive_message("Olá", conversation_id=conversation.id)

    assert response.conversation_id == conversation.id
    conversations.create.assert_not_called()
    conversations.get_for_user.assert_called_once_with(conversation.id, conversation.user_id)


async def test_receive_message_does_not_persist_an_assistant_message_when_provider_fails() -> None:
    provider = FakeLLMProvider(LLMUnavailableError("indisponível"))
    service, _, _, messages, conversation = create_service(provider)

    with pytest.raises(LLMUnavailableError):
        await service.receive_message("Olá")

    assert messages.create.call_args_list == [call(conversation.id, MessageRole.USER, "Olá")]
    messages.commit.assert_called_once_with()


async def test_receive_message_propagates_a_missing_conversation_without_calling_provider() -> None:
    provider = FakeLLMProvider(LLMResponse(text="Resposta", provider="fake", model="fake-model"))
    conversations = MagicMock()
    conversations.get_for_user.side_effect = ConversationNotFoundError("não encontrada")
    service, _, conversations, messages, conversation = create_service(
        provider,
        conversation_repository=conversations,
    )

    with pytest.raises(ConversationNotFoundError):
        await service.receive_message("Olá", conversation_id=conversation.id)

    messages.create.assert_not_called()
    assert provider.requests == []


@pytest.mark.parametrize("message", ["", "   "])
async def test_receive_message_rejects_empty_content(message: str) -> None:
    provider = FakeLLMProvider(LLMResponse(text="Resposta", provider="fake", model="fake-model"))
    service, users, conversations, messages, _ = create_service(provider)

    with pytest.raises(ValueError, match="não pode estar vazia"):
        await service.receive_message(message)

    users.get_or_create_internal_user.assert_not_called()
    conversations.create.assert_not_called()
    messages.create.assert_not_called()
    assert provider.requests == []


def create_tool_enabled_service(
    provider: LLMProvider,
    handler: MagicMock,
    additional_handlers: dict[str, MagicMock] | None = None,
    appointment_service: MagicMock | None = None,
) -> tuple[AssistantService, MagicMock, MagicMock, Conversation]:
    user = User(id=uuid4(), name="Usuario interno")
    conversation = Conversation(id=uuid4(), user_id=user.id)
    users = MagicMock()
    conversations = MagicMock()
    messages = MagicMock()
    audit_calls = MagicMock()
    users.get_or_create_internal_user.return_value = user
    conversations.create.return_value = conversation
    conversations.get_for_user.return_value = conversation
    stored_messages: list[Message] = []

    def create_message(conversation_id: object, role: MessageRole, content: str) -> Message:
        created_message = Message(conversation_id=conversation_id, role=role, content=content)
        stored_messages.append(created_message)
        return created_message

    messages.create.side_effect = create_message
    messages.list_recent.side_effect = lambda _: list(stored_messages)
    registry = ToolRegistry()
    service = AssistantService(
        provider=provider,
        user_repository=users,
        conversation_repository=conversations,
        message_repository=messages,
        timezone="America/Sao_Paulo",
        context_message_limit=20,
        tool_registry=registry,
        tool_policy=ToolPolicy(
            registry=registry,
            context_validator=MagicMock(),
            pending_confirmations=PendingConfirmationStore(),
        ),
        tool_executor=ToolExecutor(
            registry,
            {"financial_summary": handler, **(additional_handlers or {})},
        ),
        tool_call_repository=audit_calls,
        clock=lambda: datetime(2026, 8, 13, 9, 0, tzinfo=ZoneInfo("America/Sao_Paulo")),
        request_id_factory=lambda: "request-id",
        appointment_service=appointment_service,
    )
    return service, messages, audit_calls, conversation


async def test_receive_message_requires_a_matching_confirmation_before_an_ambiguous_tool() -> None:
    provider = SequencedLLMProvider(
        [
            LLMResponse(
                tool_call=LLMToolCall(
                    id="call-1",
                    name="cancel_appointment",
                    arguments={"appointment_id": "bb77cff2-579f-4e1b-b16e-a1688c9c4cac"},
                ),
                provider="fake",
                model="fake-model",
            ),
            LLMResponse(text="O compromisso foi cancelado.", provider="fake", model="fake-model"),
        ]
    )
    cancel_handler = MagicMock(
        return_value=AppointmentData(
            appointment_id="appointment-1",
            title="Consulta",
            start_datetime="2026-08-14T09:00:00-03:00",
        )
    )
    service, _, audit_calls, conversation = create_tool_enabled_service(
        provider,
        MagicMock(),
        additional_handlers={"cancel_appointment": cancel_handler},
    )

    pending = await service.receive_message("Cancele a consulta")

    assert pending.status == "pending_confirmation"
    assert pending.confirmation_id is not None
    assert cancel_handler.call_count == 0
    assert [call.kwargs["status"] for call in audit_calls.create.call_args_list] == [
        ToolCallStatus.PENDING_CONFIRMATION
    ]
    with pytest.raises(ToolConfirmationError):
        await service.receive_message(
            "confirmo",
            conversation_id=conversation.id,
            confirmation_id=uuid4(),
        )
    assert cancel_handler.call_count == 0

    completed = await service.receive_message(
        "confirmo",
        conversation_id=conversation.id,
        confirmation_id=pending.confirmation_id,
    )

    assert completed.status == "completed"
    assert completed.response == "O compromisso foi cancelado."
    cancel_handler.assert_called_once()
    assert [call.kwargs["status"] for call in audit_calls.create.call_args_list] == [
        ToolCallStatus.PENDING_CONFIRMATION,
        ToolCallStatus.REJECTED,
        ToolCallStatus.ATTEMPTED,
        ToolCallStatus.SUCCESS,
    ]
    assert provider.requests[1].tools == []


async def test_appointment_ambiguity_requires_a_safe_selection_before_confirmation() -> None:
    first_id = uuid4()
    second_id = uuid4()
    provider = SequencedLLMProvider(
        [
            LLMResponse(
                tool_call=LLMToolCall(
                    id="call-1",
                    name="cancel_appointment",
                    arguments={"reference_title": "Dentista"},
                ),
                provider="fake",
                model="fake-model",
            ),
            LLMResponse(text="O compromisso foi cancelado.", provider="fake", model="fake-model"),
        ]
    )
    appointment_service = MagicMock(spec=AppointmentService)
    appointment_service.resolve_cancellation.return_value = AppointmentReferenceResolution(
        AppointmentResolutionStatus.AMBIGUOUS,
        (
            AppointmentData(
                appointment_id=str(first_id),
                title="Dentista",
                start_datetime="2026-08-20T15:00:00-03:00",
            ),
            AppointmentData(
                appointment_id=str(second_id),
                title="Dentista",
                start_datetime="2026-08-21T15:00:00-03:00",
            ),
        ),
    )
    cancel_handler = MagicMock(
        return_value=AppointmentData(
            appointment_id=str(second_id),
            title="Dentista",
            start_datetime="2026-08-21T15:00:00-03:00",
        )
    )
    service, _, audit_calls, conversation = create_tool_enabled_service(
        provider,
        MagicMock(),
        additional_handlers={"cancel_appointment": cancel_handler},
        appointment_service=appointment_service,
    )

    pending = await service.receive_message("Cancele o dentista")

    assert pending.status == "pending_confirmation"
    assert [option.appointment_id for option in pending.confirmation_options] == [
        str(first_id),
        str(second_id),
    ]
    with pytest.raises(ToolConfirmationError):
        await service.receive_message(
            "confirmo",
            conversation_id=conversation.id,
            confirmation_id=pending.confirmation_id,
            selected_appointment_id=uuid4(),
        )
    cancel_handler.assert_not_called()

    completed = await service.receive_message(
        "confirmar",
        conversation_id=conversation.id,
        confirmation_id=pending.confirmation_id,
        selected_appointment_id=second_id,
    )

    assert completed.response == "O compromisso foi cancelado."
    assert cancel_handler.call_args.args[0].arguments.appointment_id == second_id
    assert [call.kwargs["status"] for call in audit_calls.create.call_args_list] == [
        ToolCallStatus.PENDING_CONFIRMATION,
        ToolCallStatus.REJECTED,
        ToolCallStatus.ATTEMPTED,
        ToolCallStatus.SUCCESS,
    ]


async def test_receive_message_executes_one_validated_tool_and_persists_the_final_response() -> (
    None
):
    provider = SequencedLLMProvider(
        [
            LLMResponse(
                tool_call=LLMToolCall(
                    id="call-1",
                    name="financial_summary",
                    arguments={"start_datetime": "2026-08-01T00:00:00-03:00"},
                ),
                provider="fake",
                model="fake-model",
            ),
            LLMResponse(text="Voce gastou R$ 85,00.", provider="fake", model="fake-model"),
        ]
    )
    handler = MagicMock(
        return_value=FinancialSummaryResult(
            income_total="0.00",
            expense_total="85.00",
            balance="-85.00",
        )
    )
    service, messages, audit_calls, conversation = create_tool_enabled_service(provider, handler)

    response = await service.receive_message("Quanto gastei?")

    assert response.response == "Voce gastou R$ 85,00."
    assert response.conversation_id == conversation.id
    assert [definition.name for definition in provider.requests[0].tools] == [
        tool.name for tool in ToolRegistry().registrations()
    ]
    assert provider.requests[1].tools == []
    assert isinstance(provider.requests[1].messages[-1], LLMToolResultMessage)
    assert provider.requests[1].messages[-1].result.status == "success"
    assert [call.args[1] for call in messages.create.call_args_list] == [
        MessageRole.USER,
        MessageRole.TOOL,
        MessageRole.ASSISTANT,
    ]
    assert [call.kwargs["status"] for call in audit_calls.create.call_args_list] == [
        ToolCallStatus.ATTEMPTED,
        ToolCallStatus.SUCCESS,
    ]
    handler.assert_called_once()


async def test_receive_message_returns_a_final_response_after_a_safe_tool_failure() -> None:
    provider = SequencedLLMProvider(
        [
            LLMResponse(
                tool_call=LLMToolCall(
                    id="call-1",
                    name="financial_summary",
                    arguments={"start_datetime": "2026-08-01T00:00:00-03:00"},
                ),
                provider="fake",
                model="fake-model",
            ),
            LLMResponse(text="Nao consegui consultar agora.", provider="fake", model="fake-model"),
        ]
    )
    handler = MagicMock(side_effect=ToolTransientError("dependency_unavailable"))
    service, messages, audit_calls, _ = create_tool_enabled_service(provider, handler)

    response = await service.receive_message("Quanto gastei?")

    assert response.response == "Nao consegui consultar agora."
    assert isinstance(provider.requests[1].messages[-1], LLMToolResultMessage)
    assert provider.requests[1].messages[-1].result.status == "error"
    assert [call.kwargs["status"] for call in audit_calls.create.call_args_list] == [
        ToolCallStatus.ATTEMPTED,
        ToolCallStatus.ERROR,
    ]
    assert messages.create.call_args_list[-1].args[1] is MessageRole.ASSISTANT
    handler.assert_called_once()


async def test_receive_message_persists_a_complete_reminder_creation_cycle() -> None:
    provider = SequencedLLMProvider(
        [
            LLMResponse(
                tool_call=LLMToolCall(
                    id="call-1",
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
        ]
    )
    reminder_handler = MagicMock(
        return_value=ReminderData(
            reminder_id="reminder-1",
            title="Ligar para João",
            scheduled_at="2026-08-20T08:00:00-03:00",
            status="pending",
        )
    )
    service, messages, audit_calls, _ = create_tool_enabled_service(
        provider,
        MagicMock(),
        additional_handlers={"create_reminder": reminder_handler},
    )

    response = await service.receive_message("Crie um lembrete.")

    assert response.response == "Lembrete criado."
    assert isinstance(provider.requests[1].messages[-1], LLMToolResultMessage)
    assert provider.requests[1].messages[-1].result.status == "success"
    assert [call.args[1] for call in messages.create.call_args_list] == [
        MessageRole.USER,
        MessageRole.TOOL,
        MessageRole.ASSISTANT,
    ]
    assert [call.kwargs["status"] for call in audit_calls.create.call_args_list] == [
        ToolCallStatus.ATTEMPTED,
        ToolCallStatus.SUCCESS,
    ]
    reminder_handler.assert_called_once()


async def test_receive_message_keeps_cancel_reminder_unavailable_without_corrupting_the_cycle() -> (
    None
):
    provider = SequencedLLMProvider(
        [
            LLMResponse(
                tool_call=LLMToolCall(
                    id="call-1",
                    name="cancel_reminder",
                    arguments={"reminder_id": "bb77cff2-579f-4e1b-b16e-a1688c9c4cac"},
                ),
                provider="fake",
                model="fake-model",
            ),
            LLMResponse(text="Cancelamento indisponível.", provider="fake", model="fake-model"),
        ]
    )
    service, messages, audit_calls, _ = create_tool_enabled_service(provider, MagicMock())

    response = await service.receive_message("Cancele o lembrete.")

    assert response.response == "Cancelamento indisponível."
    assert isinstance(provider.requests[1].messages[-1], LLMToolResultMessage)
    assert provider.requests[1].messages[-1].result.status == "error"
    assert provider.requests[1].messages[-1].result.result["error"]["code"] == "tool_unavailable"
    assert [call.kwargs["status"] for call in audit_calls.create.call_args_list] == [
        ToolCallStatus.ATTEMPTED,
        ToolCallStatus.ERROR,
    ]
    assert messages.create.call_args_list[-1].args[1] is MessageRole.ASSISTANT


async def test_receive_message_stops_an_invalid_tool_chain_without_executing_a_second_tool() -> (
    None
):
    provider = SequencedLLMProvider(
        [
            LLMResponse(
                tool_call=LLMToolCall(
                    id="call-1",
                    name="financial_summary",
                    arguments={"start_datetime": "2026-08-01T00:00:00-03:00"},
                ),
                provider="fake",
                model="fake-model",
            ),
            LLMResponse(
                tool_call=LLMToolCall(
                    id="call-2",
                    name="financial_summary",
                    arguments={"start_datetime": "2026-08-01T00:00:00-03:00"},
                ),
                provider="fake",
                model="fake-model",
            ),
        ]
    )
    handler = MagicMock(
        return_value=FinancialSummaryResult(
            income_total="0.00",
            expense_total="85.00",
            balance="-85.00",
        )
    )
    service, _, audit_calls, _ = create_tool_enabled_service(provider, handler)

    response = await service.receive_message("Quanto gastei?")

    assert "segurança" in response.response
    assert [call.kwargs["status"] for call in audit_calls.create.call_args_list] == [
        ToolCallStatus.ATTEMPTED,
        ToolCallStatus.SUCCESS,
        ToolCallStatus.REJECTED,
    ]
    handler.assert_called_once()
