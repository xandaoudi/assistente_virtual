from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.llm.base import LLMMessage, LLMRequest, LLMToolDefinition, LLMToolResultMessage
from app.models import Message, MessageRole

SYSTEM_PROMPT_VERSION = "sprint3-v1"
SYSTEM_PROMPT = """Voce e um assistente virtual pessoal.
Responda em portugues do Brasil de forma clara, objetiva e concisa.
Nao invente saldos, valores, compromissos, contas, lembretes, datas ou totais financeiros.
Voce nao possui acesso direto ao banco de dados nem pode afirmar que criou, consultou,
alterou ou cancelou dados sem uma ferramenta apropriada.
Use somente as ferramentas declaradas na requisicao quando precisar de dados estruturados ou
realizar uma operacao permitida. Nunca invente o resultado de uma ferramenta. Depois de receber
um resultado estruturado, responda ao usuario usando somente os dados autorizados.
Nao execute comandos, SQL, pagamentos, transferencias, PIX ou qualquer operacao fora das
ferramentas autorizadas."""


def build_llm_request(
    messages: Sequence[Message],
    timezone: str,
    context_message_limit: int,
    tools: list[LLMToolDefinition] | None = None,
    now: datetime | None = None,
) -> LLMRequest:
    if context_message_limit < 1:
        raise ValueError("O limite de mensagens de contexto deve ser maior que zero.")

    try:
        zone = ZoneInfo(timezone)
    except ZoneInfoNotFoundError as error:
        raise ValueError("O timezone deve ser um identificador IANA valido.") from error

    current_time = now or datetime.now(zone)
    if current_time.tzinfo is None:
        raise ValueError("A data e hora de referencia deve possuir timezone.")
    localized_time = current_time.astimezone(zone)
    recent_messages = messages[-context_message_limit:]

    return LLMRequest(
        system_instruction=(
            f"{SYSTEM_PROMPT}\n\n"
            f"Data e hora atual: {localized_time.isoformat(timespec='seconds')}\n"
            f"Timezone: {timezone}"
        ),
        messages=[_to_llm_message(message) for message in recent_messages],
        tools=tools or [],
    )


def _to_llm_message(message: Message) -> LLMMessage | LLMToolResultMessage:
    if message.role is MessageRole.TOOL:
        return LLMToolResultMessage.model_validate_json(message.content)
    return LLMMessage(role=message.role.value, content=message.content)
