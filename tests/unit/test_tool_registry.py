from datetime import datetime, timezone

import pytest
from pydantic import BaseModel

from app.tools.registry import (
    ALLOWED_TOOL_NAMES,
    DEFAULT_REGISTERED_TOOLS,
    DisabledToolError,
    DuplicateToolError,
    RegisteredTool,
    ToolCategory,
    ToolRegistry,
    UnknownToolError,
)
from app.tools.schemas import CreateTransactionArguments, FinancialSummaryResult


def test_default_registry_exposes_only_the_spec_allowlist_in_a_stable_order() -> None:
    registry = ToolRegistry()

    assert [tool.name for tool in registry.registrations()] == [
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
    ]
    assert {tool.name for tool in registry.registrations()} == ALLOWED_TOOL_NAMES
    assert [definition.name for definition in registry.definitions()] == [
        tool.name for tool in DEFAULT_REGISTERED_TOOLS
    ]


def test_default_registry_classifies_tools_and_exposes_argument_and_result_schemas() -> None:
    registry = ToolRegistry()

    assert registry.get("list_transactions").category is ToolCategory.QUERY
    assert registry.get("create_transaction").category is ToolCategory.CREATION
    assert registry.get("mark_bill_as_paid").category is ToolCategory.AMBIGUOUS_OPERATION
    assert registry.get("create_transaction").arguments_model is CreateTransactionArguments
    assert registry.get("financial_summary").result_model is FinancialSummaryResult
    definition = registry.get("create_transaction").to_llm_definition()
    assert definition.parameters["type"] == "object"
    assert set(definition.parameters["properties"]) == {
        "type",
        "amount",
        "description",
        "category",
        "occurred_at",
    }


def test_registered_schemas_accept_structured_domain_values() -> None:
    arguments = CreateTransactionArguments(
        type="expense",
        amount="85.00",
        description="Almoço",
        category="alimentacao",
        occurred_at=datetime(2026, 8, 13, 12, 0, tzinfo=timezone.utc),
    )
    result = FinancialSummaryResult(income_total="100.00", expense_total="85.00", balance="15.00")

    assert str(arguments.amount) == "85.00"
    assert str(result.balance) == "15.00"


def test_registry_rejects_unknown_duplicate_and_disabled_tools() -> None:
    unknown_tool = RegisteredTool(
        name="execute_shell",
        description="Ferramenta proibida.",
        category=ToolCategory.QUERY,
        arguments_model=BaseModel,
        result_model=BaseModel,
    )
    disabled_tool = RegisteredTool(
        name="list_transactions",
        description="Lista transações.",
        category=ToolCategory.QUERY,
        arguments_model=CreateTransactionArguments,
        result_model=FinancialSummaryResult,
        enabled=False,
    )

    with pytest.raises(UnknownToolError):
        ToolRegistry([unknown_tool])
    with pytest.raises(DuplicateToolError):
        ToolRegistry([DEFAULT_REGISTERED_TOOLS[0], DEFAULT_REGISTERED_TOOLS[0]])

    registry = ToolRegistry([disabled_tool])
    with pytest.raises(DisabledToolError):
        registry.get("list_transactions")
    with pytest.raises(UnknownToolError):
        registry.get("pix_transfer")
    assert registry.definitions() == []
