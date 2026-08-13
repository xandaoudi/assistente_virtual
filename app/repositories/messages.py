from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Message, MessageRole
from app.repositories.base import Repository


class MessageRepository(Repository):
    def __init__(self, session: Session, context_message_limit: int = 20) -> None:
        super().__init__(session)
        if context_message_limit < 1:
            raise ValueError("O limite de mensagens de contexto deve ser maior que zero.")
        self._context_message_limit = context_message_limit

    def create(self, conversation_id: UUID, role: MessageRole, content: str) -> Message:
        message = Message(conversation_id=conversation_id, role=role, content=content)
        self._session.add(message)
        self._session.flush()
        return message

    def list_recent(self, conversation_id: UUID, limit: int | None = None) -> list[Message]:
        query_limit = limit if limit is not None else self._context_message_limit
        if query_limit < 1:
            raise ValueError("O limite de mensagens de contexto deve ser maior que zero.")

        statement = (
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(query_limit)
        )
        messages = list(self._session.scalars(statement).all())
        messages.reverse()
        return messages
