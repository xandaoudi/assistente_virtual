from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.assistant.service import AssistantService
from app.config import get_settings
from app.database import check_database_connection, dispose_engine
from app.dependencies import get_assistant_service
from app.llm.base import LLMError, LLMRateLimitError, LLMTimeoutError, LLMUnavailableError
from app.llm.router import close_llm_provider, get_llm_provider
from app.repositories import ConversationNotFoundError, RepositoryError
from app.schemas.chat import ChatConfirmationResponse, ChatRequest, ChatResponse
from app.schemas.health import HealthResponse
from app.tools import ToolConfirmationError, ToolExecutionRejectedError, ToolPolicyError
from app.workers import create_reminder_scheduler

APP_NAME = "Assistente Virtual Pessoal"
APP_VERSION = "0.1.0"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    reminder_scheduler = create_reminder_scheduler(settings)
    try:
        if settings.llm_provider is not None:
            get_llm_provider()
        reminder_scheduler.start()
        yield
    finally:
        try:
            reminder_scheduler.shutdown()
        finally:
            try:
                await close_llm_provider()
            finally:
                dispose_engine()


def create_app() -> FastAPI:
    application = FastAPI(
        title=APP_NAME,
        version=APP_VERSION,
        description="API do Assistente Virtual Pessoal.",
        lifespan=lifespan,
    )
    application.add_api_route(
        "/health",
        health_check,
        methods=["GET"],
        response_model=HealthResponse,
        responses={503: {"description": "Banco de dados indisponível."}},
        tags=["health"],
    )
    application.add_api_route(
        "/api/v1/chat",
        chat,
        methods=["POST"],
        response_model=ChatResponse | ChatConfirmationResponse,
        responses={
            404: {"description": "Conversa não encontrada."},
            409: {"description": "Confirmação inválida ou indisponível."},
            422: {"description": "Solicitação de ferramenta inválida."},
            429: {"description": "Limite do provider excedido."},
            500: {"description": "Não foi possível processar a solicitação."},
            502: {"description": "Falha ao comunicar com o provider."},
            503: {"description": "Provider indisponível."},
            504: {"description": "Timeout do provider."},
        },
        tags=["chat"],
    )
    application.middleware("http")(request_id_middleware)
    application.add_exception_handler(RequestValidationError, request_validation_error_handler)
    application.add_exception_handler(
        ConversationNotFoundError, conversation_not_found_error_handler
    )
    application.add_exception_handler(LLMRateLimitError, llm_rate_limit_error_handler)
    application.add_exception_handler(LLMTimeoutError, llm_timeout_error_handler)
    application.add_exception_handler(LLMUnavailableError, llm_unavailable_error_handler)
    application.add_exception_handler(LLMError, llm_error_handler)
    application.add_exception_handler(ToolConfirmationError, tool_confirmation_error_handler)
    application.add_exception_handler(ToolPolicyError, tool_policy_error_handler)
    application.add_exception_handler(ToolExecutionRejectedError, tool_execution_error_handler)
    application.add_exception_handler(RepositoryError, internal_error_handler)
    application.add_exception_handler(Exception, internal_error_handler)
    return application


def health_check() -> HealthResponse | JSONResponse:
    try:
        check_database_connection()
    except SQLAlchemyError:
        return JSONResponse(status_code=503, content={"status": "unavailable"})

    return HealthResponse(status="ok")


async def chat(
    request: Request,
    payload: ChatRequest,
    assistant_service: Annotated[AssistantService, Depends(get_assistant_service)],
) -> ChatResponse | ChatConfirmationResponse:
    if len(payload.message) > get_settings().chat_message_max_length:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="A mensagem excede o limite permitido.",
        )

    result = await assistant_service.receive_message(
        message=payload.message,
        conversation_id=payload.conversation_id,
        request_id=request.state.request_id,
        confirmation_id=payload.confirmation_id,
        selected_appointment_id=payload.selected_appointment_id,
    )
    if result.status == "pending_confirmation":
        if result.confirmation_id is None:
            raise RuntimeError("A resposta de confirmação não possui identificador.")
        return ChatConfirmationResponse(
            conversation_id=result.conversation_id,
            confirmation_id=result.confirmation_id,
            response=result.response,
            options=result.confirmation_options,
        )
    return ChatResponse(conversation_id=result.conversation_id, response=result.response)


async def request_id_middleware(request: Request, call_next):
    request_id = normalize_request_id(request.headers.get("X-Request-ID"))
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


def normalize_request_id(value: str | None) -> str:
    if value is not None:
        try:
            return str(UUID(value))
        except ValueError:
            pass
    return str(uuid4())


def error_response(status_code: int, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"detail": detail})


async def request_validation_error_handler(_: Request, __: RequestValidationError) -> JSONResponse:
    return error_response(status.HTTP_422_UNPROCESSABLE_CONTENT, "Requisição inválida.")


async def conversation_not_found_error_handler(
    _: Request,
    __: ConversationNotFoundError,
) -> JSONResponse:
    return error_response(status.HTTP_404_NOT_FOUND, "Conversa não encontrada.")


async def llm_rate_limit_error_handler(_: Request, __: LLMRateLimitError) -> JSONResponse:
    return error_response(
        status.HTTP_429_TOO_MANY_REQUESTS, "O provider está temporariamente limitado."
    )


async def llm_timeout_error_handler(_: Request, __: LLMTimeoutError) -> JSONResponse:
    return error_response(status.HTTP_504_GATEWAY_TIMEOUT, "O provider demorou para responder.")


async def llm_unavailable_error_handler(_: Request, __: LLMUnavailableError) -> JSONResponse:
    return error_response(status.HTTP_503_SERVICE_UNAVAILABLE, "O provider está indisponível.")


async def llm_error_handler(_: Request, __: LLMError) -> JSONResponse:
    return error_response(
        status.HTTP_502_BAD_GATEWAY, "Não foi possível obter uma resposta do provider."
    )


async def tool_confirmation_error_handler(
    _: Request,
    __: ToolConfirmationError,
) -> JSONResponse:
    return error_response(status.HTTP_409_CONFLICT, "A confirmação é inválida ou indisponível.")


async def tool_policy_error_handler(_: Request, __: ToolPolicyError) -> JSONResponse:
    return error_response(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "A solicitação de ferramenta não é válida.",
    )


async def tool_execution_error_handler(_: Request, __: ToolExecutionRejectedError) -> JSONResponse:
    return error_response(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "A ferramenta solicitada não está disponível.",
    )


async def internal_error_handler(_: Request, __: Exception) -> JSONResponse:
    return error_response(
        status.HTTP_500_INTERNAL_SERVER_ERROR, "Não foi possível processar a solicitação."
    )


app = create_app()
