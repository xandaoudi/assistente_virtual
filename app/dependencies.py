from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.assistant.service import AssistantService
from app.config import get_settings
from app.database import get_db_session
from app.llm.router import get_llm_provider
from app.repositories import (
    AppointmentRepository,
    ConversationRepository,
    MessageRepository,
    ReminderRepository,
    ToolCallRepository,
    TransactionRepository,
    UserRepository,
)
from app.services import AppointmentService, FinancialService, ReminderService
from app.tools.appointments import AppointmentToolHandlers
from app.tools.executor import ToolExecutor
from app.tools.financial import FinancialToolHandlers
from app.tools.observability import ToolObservability
from app.tools.policy import ConversationContextValidator, PendingConfirmationStore, ToolPolicy
from app.tools.registry import ToolRegistry
from app.tools.reminders import ReminderToolHandlers

pending_confirmation_store = PendingConfirmationStore()
tool_observability = ToolObservability()


def get_assistant_service(
    session: Annotated[Session, Depends(get_db_session)],
) -> AssistantService:
    settings = get_settings()
    conversation_repository = ConversationRepository(session)
    tool_registry = ToolRegistry()
    financial_handlers = FinancialToolHandlers(FinancialService(TransactionRepository(session)))
    appointment_service = AppointmentService(AppointmentRepository(session))
    appointment_handlers = AppointmentToolHandlers(appointment_service)
    reminder_handlers = ReminderToolHandlers(ReminderService(ReminderRepository(session)))
    return AssistantService(
        provider=get_llm_provider(),
        user_repository=UserRepository(session, timezone=settings.timezone),
        conversation_repository=conversation_repository,
        message_repository=MessageRepository(
            session,
            context_message_limit=settings.conversation_context_message_limit,
        ),
        timezone=settings.timezone,
        context_message_limit=settings.conversation_context_message_limit,
        tool_registry=tool_registry,
        tool_policy=ToolPolicy(
            registry=tool_registry,
            context_validator=ConversationContextValidator(conversation_repository),
            pending_confirmations=pending_confirmation_store,
        ),
        tool_executor=ToolExecutor(
            tool_registry,
            handlers=(
                financial_handlers.handlers()
                | appointment_handlers.handlers()
                | reminder_handlers.handlers()
            ),
            observability=tool_observability,
        ),
        tool_call_repository=ToolCallRepository(session),
        tool_observability=tool_observability,
        appointment_service=appointment_service,
    )
