# Assistente Virtual Pessoal

## Estado atual

O projeto entrega a Sprint 6 do MVP: API FastAPI, PostgreSQL, migrations,
conversas persistidas, integração substituível com Gemini, tool calling seguro,
registro financeiro, agenda e lembretes persistentes. O endpoint interno
`POST /api/v1/chat` permite iniciar e continuar conversas e executar apenas
tools autorizadas.

O ponto de entrada da API é `app.main:app`.

## Pré-requisitos

- Python 3.12 ou superior;
- Docker Engine ou Docker Desktop com Docker Compose;
- uma chave do Gemini somente para usar o chat real ou o teste opt-in.

## Configuração

Crie o arquivo local de configuração:

```powershell
Copy-Item .env.example .env
```

No Linux ou macOS:

```bash
cp .env.example .env
```

Para habilitar o Gemini, preencha no `.env` valores próprios:

```text
LLM_PROVIDER=gemini
LLM_MODEL=nome_do_modelo_gemini
LLM_API_KEY=sua_chave_do_gemini
LLM_TIMEOUT_SECONDS=30
CONVERSATION_CONTEXT_MESSAGE_LIMIT=20
CHAT_MESSAGE_MAX_LENGTH=4000
```

`LLM_MODEL` e `LLM_API_KEY` são obrigatórios quando `LLM_PROVIDER=gemini`.
O timeout aceita valores maiores que 0 e até 120 segundos, o histórico aceita de 1 a 100
mensagens e o tamanho de mensagem aceita de 1 a 10.000 caracteres.

Não versione o `.env`, não envie a chave por mensagens, não a inclua em logs e
não a use em ambientes compartilhados. Para executar somente o health check,
deixe as variáveis `LLM_*` vazias.

## Desenvolvimento local

Todas as dependências Python ficam no `.venv`; não instale pacotes globalmente.

No Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

No Linux ou macOS:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

Para reinstalar as dependências no mesmo ambiente virtual:

```bash
python -m pip install --upgrade --force-reinstall -e ".[dev]"
```

Com uma `DATABASE_URL` acessível, aplique as migrations e inicie a API:

```bash
python -m alembic upgrade head
python -m uvicorn app.main:app --reload
```

## Docker Compose

Com o `.env` configurado, inicie banco, migrations e API:

```bash
docker compose up --build
```

Para execução em segundo plano:

```bash
docker compose up -d --build
docker compose ps
```

A API fica em `http://localhost:8000`, a documentação em
`http://localhost:8000/docs` e o OpenAPI em `http://localhost:8000/openapi.json`.
O PostgreSQL não publica porta no host na stack principal.

Verifique a API:

```powershell
Invoke-RestMethod http://localhost:8000/health
```

Para acompanhar diagnósticos sem expor conteúdo conversacional:

```bash
docker compose logs -f api
```

Os logs de chamada à LLM incluem identificação da requisição, latência,
provider, modelo, uso de tokens e classificação de falha. Eles não incluem a
chave, cabeçalhos de autenticação, prompt ou texto integral das mensagens.

Para encerrar os containers preservando as conversas:

```bash
docker compose down
```

O volume `postgres_data` preserva o banco entre reinicializações normais.

## Chat interno

Com Gemini configurado e a stack disponível, envie a primeira mensagem:

```powershell
$chat = Invoke-RestMethod -Method Post `
  -Uri http://localhost:8000/api/v1/chat `
  -ContentType "application/json" `
  -Headers @{ "X-Request-ID" = [guid]::NewGuid().ToString() } `
  -Body '{"message":"Olá, quem é você?"}'
$chat
```

Resposta esperada:

```json
{
  "conversation_id": "identificador-da-conversa",
  "response": "Resposta gerada pelo assistente."
}
```

Para continuar a mesma conversa, reutilize o identificador recebido:

```powershell
$body = @{
  message = "Pode resumir sua resposta?"
  conversation_id = $chat.conversation_id
} | ConvertTo-Json

Invoke-RestMethod -Method Post `
  -Uri http://localhost:8000/api/v1/chat `
  -ContentType "application/json" `
  -Body $body
```

O cabeçalho `X-Request-ID` é devolvido na resposta. Se ele não for enviado com
um UUID válido, a API cria um novo identificador de correlação.

| Situação | Resposta HTTP |
| --- | --- |
| Mensagem inválida ou maior que o limite | 422 |
| Conversa inexistente | 404 |
| Limite do provider | 429 |
| Falha de comunicação com o provider | 502 ou 503 |
| Timeout do provider | 504 |
| Confirmação inválida ou indisponível | 409 |
| Solicitação de tool inválida ou indisponível | 422 |
| Falha interna de persistência | 500 |

As respostas de erro são intencionalmente genéricas. Consulte os logs da API
usando o `X-Request-ID` para diagnóstico.

## Tool calling seguro

A LLM apenas pode solicitar tools declaradas pelo backend. Antes da execução,
o sistema valida o nome, os argumentos e o contexto da conversa. Cada
requisição permite no máximo uma execução de tool; não há retry automático de
operações com efeito persistente.

As operações ambíguas `cancel_appointment` e `mark_bill_as_paid` ficam
pendentes. Para confirmá-las, envie `confirmar` ou `confirmo` junto com o
`conversation_id` e o `confirmation_id` recebidos. Um cancelamento de agenda
com mais de um candidato exige também um `selected_appointment_id` retornado em
`options`. `cancel_reminder` permanece declarado na allowlist, mas não possui
handler nesta sprint e retorna uma indisponibilidade controlada.

```json
{
  "message": "confirmo",
  "conversation_id": "identificador-da-conversa",
  "confirmation_id": "identificador-da-confirmacao"
}
```

Somente as doze tools da allowlist da SPEC são declaradas ao provider:
`create_appointment`, `list_appointments`, `cancel_appointment`,
`create_reminder`, `list_reminders`, `cancel_reminder`, `create_bill`,
`list_bills`, `mark_bill_as_paid`, `create_transaction`, `list_transactions` e
`financial_summary`. Shell, SQL arbitrário, PIX, transferência, pagamento
bancário e compras não são expostos nem executáveis.

`create_appointment`, `list_appointments`, `cancel_appointment`,
`create_reminder`, `list_reminders` e as três tools financeiras possuem handler
e persistência. `cancel_reminder` e as tools de contas continuam sem handler;
uma chamada autorizada sem handler recebe uma resposta controlada de
indisponibilidade.

Toda tentativa gera audit log com usuário interno, conversa, tool, status,
duração, classificação de falha e `request_id`. Os logs e as respostas HTTP não
incluem argumentos completos, resultados integrais, prompts, chaves, tokens ou
senhas. As métricas em processo contabilizam chamadas, recusas, confirmações
pendentes, falhas e duração acumulada.

## Agenda pelo chat interno

Agenda também é solicitada em linguagem natural por `POST /api/v1/chat`; não há
endpoint público separado para compromissos. As datas enviadas às tools são
absolutas, possuem timezone e são normalizadas para `America/Sao_Paulo`. O título
e o local aceitam até 255 caracteres, o fim, quando informado, deve ser posterior
ao início, e datas relativas não chegam ao domínio de agenda.

Com Gemini configurado, estes exemplos usam o mesmo cabeçalho de correlação:

```powershell
$headers = @{ "X-Request-ID" = [guid]::NewGuid().ToString() }

$appointment = Invoke-RestMethod -Method Post `
  -Uri http://localhost:8000/api/v1/chat `
  -ContentType "application/json" `
  -Headers $headers `
  -Body '{"message":"Crie uma consulta com o dentista em 20 de agosto às 9h."}'

$conversationId = $appointment.conversation_id

Invoke-RestMethod -Method Post `
  -Uri http://localhost:8000/api/v1/chat `
  -ContentType "application/json" `
  -Headers $headers `
  -Body (@{ message = "Liste meus compromissos desta semana."; conversation_id = $conversationId } | ConvertTo-Json)
```

Ao cancelar uma referência ambígua, a API responde com
`status: "pending_confirmation"`, `conversation_id`, `confirmation_id` e opções
seguras contendo apenas `appointment_id`, título e início. Escolha uma dessas
opções e envie uma confirmação explícita:

```powershell
$pending = Invoke-RestMethod -Method Post `
  -Uri http://localhost:8000/api/v1/chat `
  -ContentType "application/json" `
  -Headers $headers `
  -Body (@{ message = "Cancele o dentista."; conversation_id = $conversationId } | ConvertTo-Json)

$confirmation = @{
  message = "confirmo"
  conversation_id = $pending.conversation_id
  confirmation_id = $pending.confirmation_id
  selected_appointment_id = $pending.options[0].appointment_id
} | ConvertTo-Json

Invoke-RestMethod -Method Post `
  -Uri http://localhost:8000/api/v1/chat `
  -ContentType "application/json" `
  -Headers $headers `
  -Body $confirmation
```

Uma seleção inválida, expirada ou pertencente a outra conversa ou usuário retorna
erro seguro sem cancelar nenhum compromisso. A agenda não oferece recorrência e
não integra Google Calendar, Outlook Calendar ou qualquer calendário externo
nesta sprint.

## Finanças pelo chat interno

As operações financeiras são solicitadas em linguagem natural pelo mesmo endpoint
`POST /api/v1/chat`; não existem endpoints públicos para criar ou alterar
transações diretamente. A chave do Gemini fica somente no `.env` do servidor e não
é enviada nas requisições abaixo.

```powershell
$headers = @{ "X-Request-ID" = [guid]::NewGuid().ToString() }

Invoke-RestMethod -Method Post `
  -Uri http://localhost:8000/api/v1/chat `
  -ContentType "application/json" `
  -Headers $headers `
  -Body '{"message":"Gastei R$ 92 no supermercado."}'

Invoke-RestMethod -Method Post `
  -Uri http://localhost:8000/api/v1/chat `
  -ContentType "application/json" `
  -Headers $headers `
  -Body '{"message":"Recebi R$ 5000 de salário."}'

Invoke-RestMethod -Method Post `
  -Uri http://localhost:8000/api/v1/chat `
  -ContentType "application/json" `
  -Headers $headers `
  -Body '{"message":"Liste minhas transações deste mês."}'

Invoke-RestMethod -Method Post `
  -Uri http://localhost:8000/api/v1/chat `
  -ContentType "application/json" `
  -Headers $headers `
  -Body '{"message":"Qual é o meu resumo financeiro deste mês?"}'
```

Para manter o contexto, envie o `conversation_id` recebido na resposta nas
requisições seguintes. O `X-Request-ID` é devolvido em cada resposta e serve para
correlacionar logs e registros de auditoria, sem revelar dados financeiros.

As categorias aceitas são `alimentacao`, `mercado`, `transporte`, `moradia`,
`saude`, `lazer`, `educacao`, `assinaturas`, `contas`, `salario`,
`investimentos` e `outros`. Os valores monetários são validados como `Decimal` e
armazenados com duas casas decimais; valores binários de ponto flutuante não são
aceitos. Datas usadas pelas tools incluem timezone, e o assistente usa o timezone
configurado no servidor para interpretar referências como "hoje" e "este mês".

O escopo financeiro atual é registrar receitas e despesas, listar transações e
calcular resumos no backend. PIX, transferências, pagamentos bancários, boletos,
compras e Open Finance permanecem indisponíveis. Não há movimentação de dinheiro
nem integração bancária por esta API.

## Lembretes: operação e segurança

Lembretes são criados e consultados pelo mesmo endpoint interno
`POST /api/v1/chat`; não existe endpoint público para gravá-los diretamente.
As mensagens abaixo são exemplos de intenção para um provider configurado. A
validação local do domínio não depende de Gemini, Telegram nem rede externa:
use a suíte com provider e adapter fake ao final desta seção.

```powershell
$headers = @{ "X-Request-ID" = [guid]::NewGuid().ToString() }

$created = Invoke-RestMethod -Method Post `
  -Uri http://localhost:8000/api/v1/chat `
  -ContentType "application/json" `
  -Headers $headers `
  -Body '{"message":"Crie um lembrete para ligar para João em 20 de agosto de 2026 às 8h."}'

$conversationId = $created.conversation_id

Invoke-RestMethod -Method Post `
  -Uri http://localhost:8000/api/v1/chat `
  -ContentType "application/json" `
  -Headers $headers `
  -Body (@{ message = "Liste meus lembretes entre 20 e 27 de agosto de 2026."; conversation_id = $conversationId } | ConvertTo-Json)
```

As datas recebidas pelas tools precisam ter timezone e são normalizadas para
`America/Sao_Paulo`; datas relativas ou sem offset não chegam ao domínio. O
título é obrigatório, a descrição é opcional, e a listagem exige um intervalo
cronológico. Cada lembrete pertence ao usuário do contexto validado e tem um dos
estados `pending`, `sent` ou `cancelled`.

O PostgreSQL é a fonte de verdade para agendamento, estado e `sent_at`. Por isso,
um lembrete `pending` continua disponível depois de reiniciar a API ou o
scheduler. A cada execução, o worker busca somente itens `pending` com
`scheduled_at <= now`, bloqueia os registros para evitar processamento concorrente
e marca o item como `sent` apenas depois de a porta de entrega confirmar sucesso.
Falhas, inclusive transitórias, mantêm o lembrete pendente. O `reminder_id` é a
chave de idempotência da entrega, e uma transição já concluída não é aplicada
novamente.

### Scheduler e adapter de entrega

O scheduler permanece desativado por padrão. Para uma verificação local segura,
mantenha o adapter fake e habilite-o no `.env` antes de iniciar a API:

```text
REMINDER_NOTIFICATION_ADAPTER=fake
REMINDER_SCHEDULER_ENABLED=true
REMINDER_SCHEDULER_INTERVAL_SECONDS=60
```

O intervalo aceito vai de 10 a 3600 segundos. Cada ciclo abre uma sessão própria
de banco e é encerrado junto com o ciclo de vida da API; ele não mantém lembretes
em memória. Com `fake`, nenhum conteúdo é enviado para fora do processo: o
adapter permite exercitar sucesso e falhas determinísticas sem token, webhook ou
rede.

A entrega é definida por uma porta assíncrona independente de canal. Telegram não
é importado, configurado ou autenticado nesta sprint; não há webhook, bot, vínculo
de usuário nem recebimento de mensagens. A fronteira existe para uma integração
real futura, prevista para a Sprint 8, sem acoplar o domínio e o scheduler ao SDK
do canal.

### Auditoria, logs e validação local

Toda tentativa de tool de lembrete gera audit log com usuário interno, conversa,
tool, status, duração, classificação de falha e `request_id`. A auditoria reduz
os dados de lembrete: criação registra somente o horário e o identificador do
resultado; listagem registra o intervalo e a quantidade de itens. Título,
descrição, prompts, tokens, chaves e resultados integrais não são incluídos nos
logs nem nas respostas de erro.

Envie um UUID em `X-Request-ID` para correlacionar a resposta HTTP, audit logs e
logs da aplicação. O worker registra somente identificador do lembrete, usuário,
estado e duração. As métricas em processo contabilizam chamadas, recusas,
confirmações pendentes, falhas e duração acumulada. Erros de validação ou tools
indisponíveis retornam respostas seguras; `cancel_reminder` é um desses casos e
não altera nenhum lembrete.

Para validar o fluxo sem chamada Gemini real, execute os testes com doubles de
provider, relógio, scheduler e adapter:

```bash
pytest tests/unit -q
pytest tests/integration/test_reminder_chat_postgres.py -q
```

O segundo comando requer `TEST_DATABASE_URL` apontando para PostgreSQL de teste;
a suíte padrão não usa rede nem credenciais de canal.

## Migrations

O serviço `migrate` executa `python -m alembic upgrade head` antes de a API no
Compose ficar disponível. Localmente, use:

```bash
python -m alembic revision --autogenerate -m "descricao_da_migration"
python -m alembic upgrade head
python -m alembic current
python -m alembic downgrade -1
```

## Testes e qualidade

Todos os comandos Python devem usar o `.venv` ativado e `python -m`.

```bash
python -m pytest
python -m pytest tests/unit
python -m ruff check .
python -m ruff format --check .
```

A suíte padrão não acessa a API Gemini, não precisa de chave, rede ou cota. Os
testes de integração usam um PostgreSQL isolado quando `TEST_DATABASE_URL` está
definida; sem essa variável, eles são ignorados.

Para iniciar o banco de testes com Docker no Windows PowerShell:

```powershell
docker compose -p assistente_virtual_test -f docker-compose.yml -f docker-compose.test.yml up -d --build
$env:TEST_DATABASE_URL = "postgresql+psycopg://app:change-me@localhost:55432/assistente_virtual"
python -m pytest tests/integration
docker compose -p assistente_virtual_test -f docker-compose.yml -f docker-compose.test.yml down
```

O teste real do Gemini é separado e nunca é executado por padrão. Execute-o
somente em ambiente controlado, com uma chave temporária ou restrita:

```powershell
$env:RUN_GEMINI_LIVE_TEST = "1"
python -m pytest -m gemini_live
```

Remova essas variáveis ao terminar a validação. Não use a chave de produção em
testes locais ou pipelines sem cofre de segredos.

## Problemas comuns

| Problema | Verificação |
| --- | --- |
| API não inicia | Confirme `DATABASE_URL`; com Gemini ativo, confirme `LLM_MODEL` e `LLM_API_KEY`. |
| Chat retorna 502 ou 503 | Confira conectividade, configuração do Gemini e `docker compose logs -f api`. |
| Chat retorna 504 | Aumente `LLM_TIMEOUT_SECONDS` dentro do limite de 120 segundos ou tente novamente. |
| API não fica saudável | Consulte os logs de `db`, `migrate` e `api`. |
| Falha no banco de testes | Confirme `TEST_DATABASE_URL` e a porta `55432` da stack de teste. |
| Erro de módulo Python | Ative `.venv` e reinstale com `python -m pip install -e ".[dev]"`. |

## Fora do escopo atual

- cancelamento, recorrência, reagendamento, edição, anexos, prioridades e grupos
  de destinatários de lembretes;
- contas e integrações com calendários externos;
- Telegram completo, webhook, autenticação de usuários de canal e outros canais
  externos de notificação;
- autenticação de usuários finais e interface gráfica;
- PIX, transferência, pagamento bancário, compras, shell, SQL arbitrário,
  pesquisa web, code execution e tools nativas do Gemini;
- retries automáticos para tools com efeito persistente.
