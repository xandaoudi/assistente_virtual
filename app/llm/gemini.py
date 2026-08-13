from __future__ import annotations

import asyncio
from typing import Any

import httpx
from google import genai
from google.genai import errors, types

from app.llm.base import (
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMInvalidResponseError,
    LLMMessage,
    LLMProvider,
    LLMRateLimitError,
    LLMRequest,
    LLMResponse,
    LLMTimeoutError,
    LLMUnavailableError,
    LLMUsage,
)

GEMINI_PROVIDER_NAME = "gemini"


class GeminiProvider(LLMProvider):
    def __init__(
        self,
        api_key: str,
        model: str,
        timeout_seconds: float = 30,
        client: Any | None = None,
    ) -> None:
        if not api_key.strip() or not model.strip() or timeout_seconds <= 0:
            raise LLMConfigurationError("A configuração do provider Gemini é inválida.")

        self._model = model
        self._timeout_seconds = timeout_seconds
        self._client = client or genai.Client(api_key=api_key)
        self._closed = False

    @property
    def name(self) -> str:
        return GEMINI_PROVIDER_NAME

    @property
    def model(self) -> str:
        return self._model

    async def generate(self, request: LLMRequest) -> LLMResponse:
        if self._closed:
            raise LLMUnavailableError("O provider Gemini está encerrado.")

        contents, system_instruction = self._build_request_content(request)
        config = types.GenerateContentConfig(system_instruction=system_instruction)
        try:
            response = await asyncio.wait_for(
                self._client.aio.models.generate_content(
                    model=self._model,
                    contents=contents,
                    config=config,
                ),
                timeout=self._timeout_seconds,
            )
        except asyncio.TimeoutError:
            raise LLMTimeoutError("A LLM excedeu o tempo limite de resposta.") from None
        except errors.APIError as error:
            raise self._map_api_error(error) from None
        except (httpx.HTTPError, OSError):
            raise LLMUnavailableError("A LLM está indisponível no momento.") from None

        return self._build_response(response)

    async def close(self) -> None:
        if self._closed:
            return

        try:
            await self._client.aio.aclose()
        finally:
            self._client.close()
            self._closed = True

    def _build_request_content(self, request: LLMRequest) -> tuple[list[types.Content], str | None]:
        system_instructions = [request.system_instruction] if request.system_instruction else []
        contents: list[types.Content] = []
        for message in request.messages:
            if message.role == "system":
                system_instructions.append(message.content)
                continue
            if message.role == "tool":
                raise LLMConfigurationError("Mensagens de tool não são suportadas nesta sprint.")
            contents.append(self._to_gemini_content(message))

        if not contents:
            raise LLMConfigurationError(
                "A requisição não possui mensagens compatíveis com o Gemini."
            )

        system_instruction = "\n\n".join(system_instructions) if system_instructions else None
        return contents, system_instruction

    @staticmethod
    def _to_gemini_content(message: LLMMessage) -> types.Content:
        role = "model" if message.role == "assistant" else "user"
        return types.Content(role=role, parts=[types.Part(text=message.content)])

    def _build_response(self, response: Any) -> LLMResponse:
        prompt_feedback = getattr(response, "prompt_feedback", None)
        if prompt_feedback and getattr(prompt_feedback, "block_reason", None):
            raise LLMInvalidResponseError(
                "A resposta da LLM foi bloqueada ou não possui conteúdo utilizável."
            )

        text = getattr(response, "text", None)
        if not isinstance(text, str) or not text.strip():
            raise LLMInvalidResponseError(
                "A resposta da LLM foi bloqueada ou não possui conteúdo utilizável."
            )

        return LLMResponse(
            text=text,
            provider=GEMINI_PROVIDER_NAME,
            model=self._model,
            request_id=self._get_optional_string(response, "response_id"),
            usage=self._get_usage(response),
        )

    @staticmethod
    def _get_optional_string(value: Any, attribute: str) -> str | None:
        result = getattr(value, attribute, None)
        return result if isinstance(result, str) and result.strip() else None

    @staticmethod
    def _get_usage(response: Any) -> LLMUsage | None:
        usage = getattr(response, "usage_metadata", None)
        if usage is None:
            return None

        input_tokens = getattr(usage, "prompt_token_count", None)
        output_tokens = getattr(usage, "candidates_token_count", None)
        total_tokens = getattr(usage, "total_token_count", None)
        if not any(
            isinstance(value, int) and value >= 0
            for value in (input_tokens, output_tokens, total_tokens)
        ):
            return None

        return LLMUsage(
            input_tokens=input_tokens
            if isinstance(input_tokens, int) and input_tokens >= 0
            else None,
            output_tokens=output_tokens
            if isinstance(output_tokens, int) and output_tokens >= 0
            else None,
            total_tokens=total_tokens
            if isinstance(total_tokens, int) and total_tokens >= 0
            else None,
        )

    @staticmethod
    def _map_api_error(error: errors.APIError) -> Exception:
        if error.code in {400, 404, 422}:
            return LLMConfigurationError("Não foi possível usar a configuração da LLM.")
        if error.code in {401, 403}:
            return LLMAuthenticationError("Não foi possível autenticar na LLM.")
        if error.code == 429:
            return LLMRateLimitError("O limite de uso da LLM foi atingido.")
        if error.code in {408, 504}:
            return LLMTimeoutError("A LLM excedeu o tempo limite de resposta.")
        return LLMUnavailableError("A LLM está indisponível no momento.")
