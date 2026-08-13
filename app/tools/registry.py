from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from pydantic import BaseModel

from app.llm.base import LLMToolDefinition
from app.tools.schemas import (
    AppointmentData,
    AppointmentListResult,
    BillData,
    BillListResult,
    CancelAppointmentArguments,
    CancelReminderArguments,
    CreateAppointmentArguments,
    CreateBillArguments,
    CreateReminderArguments,
    CreateTransactionArguments,
    FinancialSummaryArguments,
    FinancialSummaryResult,
    ListAppointmentsArguments,
    ListBillsArguments,
    ListRemindersArguments,
    ListTransactionsArguments,
    MarkBillAsPaidArguments,
    ReminderData,
    ReminderListResult,
    TransactionData,
    TransactionListResult,
)


class ToolRegistryError(ValueError):
    pass


class UnknownToolError(ToolRegistryError):
    pass


class DuplicateToolError(ToolRegistryError):
    pass


class DisabledToolError(ToolRegistryError):
    pass


class ToolCategory(StrEnum):
    QUERY = "query"
    CREATION = "creation"
    AMBIGUOUS_OPERATION = "ambiguous_operation"


@dataclass(frozen=True)
class RegisteredTool:
    name: str
    description: str
    category: ToolCategory
    arguments_model: type[BaseModel]
    result_model: type[BaseModel]
    enabled: bool = True

    def to_llm_definition(self) -> LLMToolDefinition:
        return LLMToolDefinition(
            name=self.name,
            description=self.description,
            parameters=self.arguments_model.model_json_schema(),
        )


ALLOWED_TOOL_NAMES = frozenset(
    {
        "create_appointment",
        "list_appointments",
        "cancel_appointment",
        "create_reminder",
        "list_reminders",
        "cancel_reminder",
        "create_bill",
        "list_bills",
        "mark_bill_as_paid",
        "create_transaction",
        "list_transactions",
        "financial_summary",
    }
)


DEFAULT_REGISTERED_TOOLS = (
    RegisteredTool(
        name="create_appointment",
        description="Cria um compromisso com data e hora definidas.",
        category=ToolCategory.CREATION,
        arguments_model=CreateAppointmentArguments,
        result_model=AppointmentData,
    ),
    RegisteredTool(
        name="list_appointments",
        description="Lista compromissos dentro de um intervalo de datas.",
        category=ToolCategory.QUERY,
        arguments_model=ListAppointmentsArguments,
        result_model=AppointmentListResult,
    ),
    RegisteredTool(
        name="cancel_appointment",
        description="Cancela um compromisso identificado.",
        category=ToolCategory.AMBIGUOUS_OPERATION,
        arguments_model=CancelAppointmentArguments,
        result_model=AppointmentData,
    ),
    RegisteredTool(
        name="create_reminder",
        description="Cria um lembrete com data e hora definidas.",
        category=ToolCategory.CREATION,
        arguments_model=CreateReminderArguments,
        result_model=ReminderData,
    ),
    RegisteredTool(
        name="list_reminders",
        description="Lista lembretes dentro de um intervalo de datas.",
        category=ToolCategory.QUERY,
        arguments_model=ListRemindersArguments,
        result_model=ReminderListResult,
    ),
    RegisteredTool(
        name="cancel_reminder",
        description="Cancela um lembrete identificado.",
        category=ToolCategory.AMBIGUOUS_OPERATION,
        arguments_model=CancelReminderArguments,
        result_model=ReminderData,
    ),
    RegisteredTool(
        name="create_bill",
        description="Cria uma conta a pagar.",
        category=ToolCategory.CREATION,
        arguments_model=CreateBillArguments,
        result_model=BillData,
    ),
    RegisteredTool(
        name="list_bills",
        description="Lista contas a pagar dentro de um intervalo de datas.",
        category=ToolCategory.QUERY,
        arguments_model=ListBillsArguments,
        result_model=BillListResult,
    ),
    RegisteredTool(
        name="mark_bill_as_paid",
        description="Marca uma conta identificada como paga.",
        category=ToolCategory.AMBIGUOUS_OPERATION,
        arguments_model=MarkBillAsPaidArguments,
        result_model=BillData,
    ),
    RegisteredTool(
        name="create_transaction",
        description="Registra uma receita ou despesa.",
        category=ToolCategory.CREATION,
        arguments_model=CreateTransactionArguments,
        result_model=TransactionData,
    ),
    RegisteredTool(
        name="list_transactions",
        description="Lista transações dentro de um intervalo de datas.",
        category=ToolCategory.QUERY,
        arguments_model=ListTransactionsArguments,
        result_model=TransactionListResult,
    ),
    RegisteredTool(
        name="financial_summary",
        description="Calcula um resumo financeiro dentro de um intervalo de datas.",
        category=ToolCategory.QUERY,
        arguments_model=FinancialSummaryArguments,
        result_model=FinancialSummaryResult,
    ),
)


class ToolRegistry:
    def __init__(self, tools: Iterable[RegisteredTool] = DEFAULT_REGISTERED_TOOLS) -> None:
        registrations = tuple(tools)
        self._tools = self._build_tool_index(registrations)

    def get(self, name: str) -> RegisteredTool:
        tool = self._tools.get(name)
        if tool is None:
            raise UnknownToolError("A tool solicitada não é permitida.")
        if not tool.enabled:
            raise DisabledToolError("A tool solicitada está desabilitada.")
        return tool

    def definitions(self) -> list[LLMToolDefinition]:
        return [tool.to_llm_definition() for tool in self._tools.values() if tool.enabled]

    def registrations(self) -> tuple[RegisteredTool, ...]:
        return tuple(self._tools.values())

    @staticmethod
    def _build_tool_index(tools: tuple[RegisteredTool, ...]) -> dict[str, RegisteredTool]:
        index: dict[str, RegisteredTool] = {}
        for tool in tools:
            if tool.name not in ALLOWED_TOOL_NAMES:
                raise UnknownToolError("A tool registrada não faz parte da allowlist.")
            if tool.name in index:
                raise DuplicateToolError("A tool registrada está duplicada.")
            index[tool.name] = tool
        return index
