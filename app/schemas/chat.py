from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.tools.schemas import AppointmentData


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, description="Mensagem do usuário.")
    conversation_id: UUID | None = Field(
        default=None, description="Conversa existente para continuar ou confirmar."
    )
    confirmation_id: UUID | None = Field(
        default=None, description="Identificador da confirmação pendente."
    )
    selected_appointment_id: UUID | None = Field(
        default=None,
        description="Compromisso escolhido entre as opções de um cancelamento pendente.",
    )

    @field_validator("message")
    @classmethod
    def normalize_message(cls, value: str) -> str:
        message = value.strip()
        if not message:
            raise ValueError("A mensagem não pode estar vazia.")
        return message

    @model_validator(mode="after")
    def validate_confirmation_context(self) -> "ChatRequest":
        if self.confirmation_id is not None and self.conversation_id is None:
            raise ValueError("A confirmaÃ§Ã£o exige uma conversa existente.")
        if self.selected_appointment_id is not None and self.confirmation_id is None:
            raise ValueError("A seleÃ§Ã£o exige uma confirmaÃ§Ã£o pendente.")
        return self


class ChatResponse(BaseModel):
    status: Literal["completed"] = "completed"
    conversation_id: UUID
    response: str


class ChatConfirmationResponse(BaseModel):
    status: Literal["pending_confirmation"] = "pending_confirmation"
    conversation_id: UUID
    confirmation_id: UUID
    response: str
    options: list[AppointmentData] = Field(
        default_factory=list,
        description="Opções seguras para selecionar antes de confirmar o cancelamento.",
    )
