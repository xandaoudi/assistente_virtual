from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    conversation_id: UUID | None = None
    confirmation_id: UUID | None = None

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
