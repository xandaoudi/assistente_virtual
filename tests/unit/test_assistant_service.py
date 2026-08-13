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
    LLMUnavailableError,
    LLMUsage,
)
from app.models import Conversation, Message, MessageRole, User
from app.repositories import ConversationNotFoundError


class FakeLLMProvider(LLMProvider):
    def __init__(self, response: LLMResponse | Exception) -> None:
        self._response = response
        self.requests: list[LLMRequest] = []

    async def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        if isinstance(self._response, Exception):
            raise self._response
        return self._response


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
