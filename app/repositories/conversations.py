from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Conversation
from app.repositories.base import Repository, RepositoryError


class ConversationNotFoundError(RepositoryError):
    pass


class ConversationRepository(Repository):
    def __init__(self, session: Session) -> None:
        super().__init__(session)

    def create(self, user_id: UUID) -> Conversation:
        conversation = Conversation(user_id=user_id)
        self._session.add(conversation)
        self._session.flush()
        return conversation

    def get_for_user(self, conversation_id: UUID, user_id: UUID) -> Conversation:
        statement = select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id,
        )
        conversation = self._session.scalars(statement).one_or_none()
        if conversation is None:
            raise ConversationNotFoundError("A conversa não foi encontrada.")
        return conversation
