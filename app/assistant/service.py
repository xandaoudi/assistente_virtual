from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from app.assistant.prompts import build_llm_request
from app.llm.base import LLMProvider, LLMUsage
from app.models import Conversation, MessageRole, User
from app.observability import LLMObservability
from app.repositories import ConversationRepository, MessageRepository, UserRepository

Clock = Callable[[], datetime]


class AssistantResponse(BaseModel):
    conversation_id: UUID
    response: str
    provider: str
    model: str
    request_id: str | None = None
    provider_request_id: str | None = None
    usage: LLMUsage | None = None


class AssistantService:
    def __init__(
        self,
        provider: LLMProvider,
        user_repository: UserRepository,
        conversation_repository: ConversationRepository,
        message_repository: MessageRepository,
        timezone: str,
        context_message_limit: int,
        clock: Clock | None = None,
        observability: LLMObservability | None = None,
        request_id_factory: Callable[[], str] | None = None,
    ) -> None:
        self._provider = provider
        self._user_repository = user_repository
        self._conversation_repository = conversation_repository
        self._message_repository = message_repository
        self._timezone = timezone
        self._context_message_limit = context_message_limit
        self._clock = clock or (lambda: datetime.now(ZoneInfo(timezone)))
        self._observability = observability or LLMObservability()
        self._request_id_factory = request_id_factory or (lambda: str(uuid4()))

    async def receive_message(
        self,
        message: str,
        conversation_id: UUID | None = None,
        request_id: str | None = None,
    ) -> AssistantResponse:
        content = message.strip()
        if not content:
            raise ValueError("A mensagem não pode estar vazia.")

        user = self._user_repository.get_or_create_internal_user()
        conversation = self._get_or_create_conversation(user, conversation_id)
        self._message_repository.create(conversation.id, MessageRole.USER, content)
        self._message_repository.commit()

        context = self._message_repository.list_recent(conversation.id)
        request = build_llm_request(
            messages=context,
            timezone=self._timezone,
            context_message_limit=self._context_message_limit,
            now=self._clock(),
        )
        correlation_id = request_id or self._request_id_factory()
        started_at = self._observability.start_latency_measurement()
        try:
            llm_response = await self._provider.generate(request)
        except Exception as error:
            self._observability.log_failure(
                request_id=correlation_id,
                user_id=user.id,
                started_at=started_at,
                provider=self._provider_name,
                model=self._model_name,
                error=error,
            )
            raise
        self._observability.log_success(
            request_id=correlation_id,
            user_id=user.id,
            started_at=started_at,
            provider=llm_response.provider,
            model=llm_response.model,
            usage=llm_response.usage,
            provider_request_id=llm_response.request_id,
        )
        self._message_repository.create(conversation.id, MessageRole.ASSISTANT, llm_response.text)
        self._message_repository.commit()

        return AssistantResponse(
            conversation_id=conversation.id,
            response=llm_response.text,
            provider=llm_response.provider,
            model=llm_response.model,
            request_id=correlation_id,
            provider_request_id=llm_response.request_id,
            usage=llm_response.usage,
        )

    def _get_or_create_conversation(
        self,
        user: User,
        conversation_id: UUID | None,
    ) -> Conversation:
        if conversation_id is None:
            return self._conversation_repository.create(user.id)
        return self._conversation_repository.get_for_user(conversation_id, user.id)

    @property
    def _provider_name(self) -> str:
        return getattr(self._provider, "name", self._provider.__class__.__name__)

    @property
    def _model_name(self) -> str:
        return getattr(self._provider, "model", "unknown")
