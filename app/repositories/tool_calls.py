from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ToolCall, ToolCallStatus
from app.repositories.base import Repository

SENSITIVE_AUDIT_KEYS = frozenset(
    {
        "apikey",
        "authorization",
        "password",
        "prompt",
        "secret",
        "token",
    }
)


def sanitize_audit_payload(value: object) -> object:
    if isinstance(value, dict):
        return {
            key: sanitize_audit_payload(item)
            for key, item in value.items()
            if isinstance(key, str) and not _is_sensitive_key(key)
        }
    if isinstance(value, list):
        return [sanitize_audit_payload(item) for item in value]
    return value


class ToolCallRepository(Repository):
    def __init__(self, session: Session) -> None:
        super().__init__(session)

    def create(
        self,
        user_id: UUID,
        conversation_id: UUID,
        tool_name: str,
        arguments: dict[str, object],
        status: ToolCallStatus,
        result: dict[str, object] | None = None,
        duration_ms: int = 0,
        request_id: str | None = None,
        failure_classification: str | None = None,
    ) -> ToolCall:
        if duration_ms < 0:
            raise ValueError("A duração da tool não pode ser negativa.")
        if request_id is not None and (not request_id.strip() or len(request_id) > 64):
            raise ValueError("O identificador da requisição da tool é inválido.")
        if failure_classification not in {None, "transient", "permanent", "policy", "internal"}:
            raise ValueError("A classificação de falha da tool é inválida.")
        tool_call = ToolCall(
            user_id=user_id,
            conversation_id=conversation_id,
            tool_name=tool_name,
            request_id=request_id,
            arguments=sanitize_audit_payload(arguments),
            result=sanitize_audit_payload(result) if result is not None else None,
            status=status,
            failure_classification=failure_classification,
            duration_ms=duration_ms,
        )
        self._session.add(tool_call)
        self._session.flush()
        return tool_call

    def list_for_conversation(self, conversation_id: UUID) -> list[ToolCall]:
        statement = (
            select(ToolCall)
            .where(ToolCall.conversation_id == conversation_id)
            .order_by(ToolCall.created_at.asc(), ToolCall.id.asc())
        )
        return list(self._session.scalars(statement).all())


def _is_sensitive_key(key: str) -> bool:
    normalized_key = "".join(character for character in key.casefold() if character.isalnum())
    return any(sensitive_key in normalized_key for sensitive_key in SENSITIVE_AUDIT_KEYS)
