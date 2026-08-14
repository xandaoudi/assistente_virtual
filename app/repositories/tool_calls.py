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
FINANCIAL_TOOL_ARGUMENT_FIELDS = {
    "create_transaction": frozenset({"type", "amount", "category", "occurred_at"}),
    "list_transactions": frozenset({"start_datetime", "end_datetime", "type", "category"}),
    "financial_summary": frozenset({"start_datetime", "end_datetime", "category"}),
}
FINANCIAL_TRANSACTION_RESULT_FIELDS = frozenset(
    {"transaction_id", "type", "amount", "category", "occurred_at"}
)
APPOINTMENT_TOOL_ARGUMENT_FIELDS = {
    "create_appointment": frozenset({"start_datetime", "end_datetime"}),
    "list_appointments": frozenset({"start_datetime", "end_datetime"}),
    "cancel_appointment": frozenset({"appointment_id"}),
}
REMINDER_TOOL_ARGUMENT_FIELDS = {
    "create_reminder": frozenset({"scheduled_at"}),
    "list_reminders": frozenset({"start_datetime", "end_datetime"}),
    "cancel_reminder": frozenset({"reminder_id"}),
}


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
            arguments=sanitize_tool_arguments(tool_name, arguments),
            result=sanitize_tool_result(tool_name, result) if result is not None else None,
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


def sanitize_tool_arguments(tool_name: str, arguments: dict[str, object]) -> dict[str, object]:
    sanitized = sanitize_audit_payload(arguments)
    allowed_fields = (
        FINANCIAL_TOOL_ARGUMENT_FIELDS.get(tool_name)
        or APPOINTMENT_TOOL_ARGUMENT_FIELDS.get(tool_name)
        or REMINDER_TOOL_ARGUMENT_FIELDS.get(tool_name)
    )
    if allowed_fields is None or not isinstance(sanitized, dict):
        return sanitized
    return {field: sanitized[field] for field in allowed_fields if field in sanitized}


def sanitize_tool_result(
    tool_name: str,
    result: dict[str, object],
) -> dict[str, object]:
    sanitized = sanitize_audit_payload(result)
    if (
        tool_name not in FINANCIAL_TOOL_ARGUMENT_FIELDS
        and tool_name not in APPOINTMENT_TOOL_ARGUMENT_FIELDS
        and tool_name not in REMINDER_TOOL_ARGUMENT_FIELDS
    ):
        return sanitized
    if not isinstance(sanitized, dict):
        return sanitized
    status = sanitized.get("status")
    result_payload = sanitized.get("result")
    if not isinstance(status, str) or not isinstance(result_payload, dict):
        return sanitized
    sanitized_result: dict[str, object] = {"status": status}
    error = result_payload.get("error")
    if isinstance(error, dict):
        sanitized_result["result"] = {
            "error": {field: error[field] for field in ("code", "classification") if field in error}
        }
        return sanitized_result
    data = result_payload.get("data")
    if tool_name in {"create_appointment", "cancel_appointment"} and isinstance(data, dict):
        appointment_id = data.get("appointment_id")
        if isinstance(appointment_id, str):
            sanitized_result["result"] = {"data": {"appointment_id": appointment_id}}
        return sanitized_result
    if tool_name in {"list_appointments", "list_reminders"} and isinstance(data, dict):
        items = data.get("items")
        sanitized_result["result"] = {
            "data": {"item_count": len(items) if isinstance(items, list) else 0}
        }
        return sanitized_result
    if tool_name in {"create_reminder", "cancel_reminder"} and isinstance(data, dict):
        reminder_id = data.get("reminder_id")
        if isinstance(reminder_id, str):
            sanitized_result["result"] = {"data": {"reminder_id": reminder_id}}
        return sanitized_result
    if tool_name == "create_transaction" and isinstance(data, dict):
        sanitized_result["result"] = {
            "data": {
                field: data[field] for field in FINANCIAL_TRANSACTION_RESULT_FIELDS if field in data
            }
        }
    elif tool_name == "list_transactions" and isinstance(data, dict):
        items = data.get("items")
        sanitized_result["result"] = {
            "data": {"item_count": len(items) if isinstance(items, list) else 0}
        }
    elif tool_name == "financial_summary" and isinstance(data, dict):
        sanitized_result["result"] = {"data": {"summary_available": True}}
    return sanitized_result
