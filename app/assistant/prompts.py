from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.llm.base import LLMMessage, LLMRequest
from app.models import Message

SYSTEM_PROMPT_VERSION = "sprint2-v1"
SYSTEM_PROMPT = """Você é um assistente virtual pessoal.
Responda em português do Brasil de forma clara, objetiva e concisa.
Não invente saldos, valores, compromissos, contas, lembretes, datas ou totais financeiros.
Você não possui acesso direto ao banco de dados nem pode afirmar que criou, consultou,
alterou ou cancelou dados sem uma ferramenta apropriada.
As ferramentas de agenda, lembretes, contas e finanças ainda não estão disponíveis nesta sprint.
Quando uma solicitação depender dessas ferramentas, informe a limitação de forma segura e não
alegue que a operação foi executada.
Não execute comandos, SQL, pagamentos, transferências, PIX ou qualquer operação fora das
ferramentas autorizadas."""


def build_llm_request(
    messages: Sequence[Message],
    timezone: str,
    context_message_limit: int,
    now: datetime | None = None,
) -> LLMRequest:
    if context_message_limit < 1:
        raise ValueError("O limite de mensagens de contexto deve ser maior que zero.")

    try:
        zone = ZoneInfo(timezone)
    except ZoneInfoNotFoundError as error:
        raise ValueError("O timezone deve ser um identificador IANA válido.") from error

    current_time = now or datetime.now(zone)
    if current_time.tzinfo is None:
        raise ValueError("A data e hora de referência deve possuir timezone.")
    localized_time = current_time.astimezone(zone)
    recent_messages = messages[-context_message_limit:]

    return LLMRequest(
        system_instruction=(
            f"{SYSTEM_PROMPT}\n\n"
            f"Data e hora atual: {localized_time.isoformat(timespec='seconds')}\n"
            f"Timezone: {timezone}"
        ),
        messages=[
            LLMMessage(role=message.role.value, content=message.content)
            for message in recent_messages
        ],
    )
