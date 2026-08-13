from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.assistant.service import AssistantService
from app.config import get_settings
from app.database import get_db_session
from app.llm.router import get_llm_provider
from app.repositories import ConversationRepository, MessageRepository, UserRepository


def get_assistant_service(
    session: Annotated[Session, Depends(get_db_session)],
) -> AssistantService:
    settings = get_settings()
    return AssistantService(
        provider=get_llm_provider(),
        user_repository=UserRepository(session, timezone=settings.timezone),
        conversation_repository=ConversationRepository(session),
        message_repository=MessageRepository(
            session,
            context_message_limit=settings.conversation_context_message_limit,
        ),
        timezone=settings.timezone,
        context_message_limit=settings.conversation_context_message_limit,
    )
