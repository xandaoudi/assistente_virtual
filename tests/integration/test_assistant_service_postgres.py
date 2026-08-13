import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete

from app.assistant.service import AssistantService
from app.config import get_settings
from app.database import dispose_engine, get_engine, get_session_factory
from app.llm.base import LLMProvider, LLMRequest, LLMResponse
from app.models import INTERNAL_USER_ID, User
from app.repositories import ConversationRepository, MessageRepository, UserRepository

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class FakeLLMProvider(LLMProvider):
    def __init__(self) -> None:
        self.requests: list[LLMRequest] = []

    async def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        return LLMResponse(
            text=f"Resposta {len(self.requests)}",
            provider="fake",
            model="fake-model",
        )


@pytest.mark.integration
async def test_assistant_service_persists_and_continues_a_conversation(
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
    monkeypatch.setenv("CONVERSATION_CONTEXT_MESSAGE_LIMIT", "3")
    command.upgrade(Config(str(PROJECT_ROOT / "alembic.ini")), "head")

    provider = FakeLLMProvider()
    session = get_session_factory()()
    conversation_id = None
    try:
        service = AssistantService(
            provider=provider,
            user_repository=UserRepository(session),
            conversation_repository=ConversationRepository(session),
            message_repository=MessageRepository(session, context_message_limit=3),
            timezone="America/Sao_Paulo",
            context_message_limit=3,
            request_id_factory=lambda: "test-request-id",
        )

        first_response = await service.receive_message("Primeira mensagem")
        conversation_id = first_response.conversation_id
        second_response = await service.receive_message(
            "Segunda mensagem",
            conversation_id=conversation_id,
        )
    finally:
        session.close()

    verification_session = get_session_factory()()
    try:
        messages = MessageRepository(verification_session, context_message_limit=10).list_recent(
            conversation_id
        )

        assert second_response.conversation_id == conversation_id
        assert [message.content for message in messages] == [
            "Primeira mensagem",
            "Resposta 1",
            "Segunda mensagem",
            "Resposta 2",
        ]
        assert [message.content for message in provider.requests[1].messages] == [
            "Primeira mensagem",
            "Resposta 1",
            "Segunda mensagem",
        ]
    finally:
        verification_session.execute(delete(User).where(User.id == INTERNAL_USER_ID))
        verification_session.commit()
        verification_session.close()
        dispose_engine()
        get_settings.cache_clear()
