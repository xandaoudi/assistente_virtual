from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Annotated, Literal

from pydantic import BaseModel, Field, JsonValue, field_validator, model_validator

LLMMessageRole = Literal["system", "user", "assistant", "tool"]


class LLMError(RuntimeError):
    pass


class LLMConfigurationError(LLMError):
    pass


class LLMAuthenticationError(LLMError):
    pass


class LLMRateLimitError(LLMError):
    pass


class LLMTimeoutError(LLMError):
    pass


class LLMUnavailableError(LLMError):
    pass


class LLMInvalidResponseError(LLMError):
    pass


class LLMMessage(BaseModel):
    role: LLMMessageRole
    content: str = Field(min_length=1)

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("O conteúdo da mensagem não pode estar vazio.")
        return value


class LLMToolDefinition(BaseModel):
    name: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")
    description: str = Field(min_length=1, max_length=1000)
    parameters: dict[str, JsonValue] = Field(min_length=1)

    @field_validator("name", "description")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        normalized_value = value.strip()
        if not normalized_value:
            raise ValueError("Campos textuais obrigatórios não podem estar vazios.")
        return normalized_value


class LLMToolCall(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")
    arguments: dict[str, JsonValue] = Field(min_length=1)

    @field_validator("id", "name")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        normalized_value = value.strip()
        if not normalized_value:
            raise ValueError("Campos textuais obrigatórios não podem estar vazios.")
        return normalized_value


class LLMToolResult(BaseModel):
    status: Literal["success", "error", "rejected"]
    result: JsonValue


class LLMToolResultMessage(BaseModel):
    role: Literal["tool"] = "tool"
    tool_call_id: str = Field(min_length=1, max_length=128)
    tool_name: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")
    result: LLMToolResult

    @field_validator("tool_call_id", "tool_name")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        normalized_value = value.strip()
        if not normalized_value:
            raise ValueError("Campos textuais obrigatórios não podem estar vazios.")
        return normalized_value


LLMContextMessage = Annotated[LLMMessage | LLMToolResultMessage, Field(union_mode="left_to_right")]


class LLMRequest(BaseModel):
    messages: list[LLMContextMessage] = Field(min_length=1)
    system_instruction: str | None = None
    tools: list[LLMToolDefinition] = Field(default_factory=list)

    @field_validator("system_instruction")
    @classmethod
    def validate_system_instruction(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("A instrução de sistema não pode estar vazia.")
        return value

    @field_validator("tools")
    @classmethod
    def validate_unique_tool_names(cls, value: list[LLMToolDefinition]) -> list[LLMToolDefinition]:
        names = [tool.name for tool in value]
        if len(names) != len(set(names)):
            raise ValueError("As tools da requisição devem possuir nomes únicos.")
        return value


class LLMUsage(BaseModel):
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)


class LLMResponse(BaseModel):
    text: str | None = None
    tool_call: LLMToolCall | None = None
    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    request_id: str | None = None
    usage: LLMUsage | None = None

    @field_validator("provider", "model")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Campos textuais obrigatórios não podem estar vazios.")
        return value

    @field_validator("text")
    @classmethod
    def validate_text(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("O texto da resposta não pode estar vazio.")
        return value

    @field_validator("request_id")
    @classmethod
    def validate_request_id(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("O identificador da requisição não pode estar vazio.")
        return value

    @model_validator(mode="after")
    def validate_response_content(self) -> LLMResponse:
        if (self.text is None) == (self.tool_call is None):
            raise ValueError("A resposta deve conter texto final ou uma solicitação de tool.")
        return self

    @property
    def is_tool_call(self) -> bool:
        return self.tool_call is not None

    @property
    def is_text_response(self) -> bool:
        return self.text is not None


class LLMProvider(ABC):
    @abstractmethod
    async def generate(self, request: LLMRequest) -> LLMResponse:
        raise NotImplementedError

    async def close(self) -> None:
        return None
