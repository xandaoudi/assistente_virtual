from __future__ import annotations

from collections.abc import Callable

from pydantic import BaseModel

from app.repositories import RepositoryError
from app.services import FinancialService
from app.tools.executor import ToolPermanentError, ToolTransientError
from app.tools.policy import ValidatedToolCall
from app.tools.schemas import (
    CreateTransactionArguments,
    FinancialSummaryArguments,
    ListTransactionsArguments,
)

FinancialToolHandler = Callable[[ValidatedToolCall], BaseModel]


class FinancialToolHandlers:
    def __init__(self, financial_service: FinancialService) -> None:
        self._financial_service = financial_service

    def handlers(self) -> dict[str, FinancialToolHandler]:
        return {
            "create_transaction": self.create_transaction,
            "list_transactions": self.list_transactions,
            "financial_summary": self.financial_summary,
        }

    def create_transaction(self, tool_call: ValidatedToolCall) -> BaseModel:
        arguments = _validated_arguments(tool_call, CreateTransactionArguments)
        try:
            return self._financial_service.create_transaction(tool_call.context.user_id, arguments)
        except RepositoryError:
            raise ToolTransientError("financial_storage_unavailable") from None

    def list_transactions(self, tool_call: ValidatedToolCall) -> BaseModel:
        arguments = _validated_arguments(tool_call, ListTransactionsArguments)
        try:
            return self._financial_service.list_transactions(tool_call.context.user_id, arguments)
        except RepositoryError:
            raise ToolTransientError("financial_storage_unavailable") from None

    def financial_summary(self, tool_call: ValidatedToolCall) -> BaseModel:
        arguments = _validated_arguments(tool_call, FinancialSummaryArguments)
        try:
            return self._financial_service.summarize_finances(tool_call.context.user_id, arguments)
        except RepositoryError:
            raise ToolTransientError("financial_storage_unavailable") from None


def _validated_arguments[T: BaseModel](
    tool_call: ValidatedToolCall,
    expected_type: type[T],
) -> T:
    if not isinstance(tool_call.arguments, expected_type):
        raise ToolPermanentError("invalid_financial_arguments")
    return tool_call.arguments
