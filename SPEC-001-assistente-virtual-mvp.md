# SPEC-001 — Assistente Virtual Pessoal — MVP

**Versão:** 0.1  
**Status:** Draft  
**Tipo:** Product + Technical Specification  
**Objetivo:** Definir a primeira versão funcional de um assistente virtual pessoal baseado em IA.

---

## 1. Visão do produto

O sistema será um assistente virtual pessoal acessível pelo celular através do Telegram.

O usuário poderá conversar em linguagem natural com o assistente para:

- criar compromissos;
- consultar compromissos;
- criar lembretes;
- registrar contas a pagar;
- registrar receitas;
- registrar despesas;
- consultar informações financeiras;
- receber notificações automáticas;
- conversar normalmente com a IA.

A LLM será responsável por interpretar a intenção do usuário e selecionar ferramentas.

A LLM **não será a fonte de verdade dos dados**.

Dados financeiros, compromissos e lembretes serão armazenados de forma estruturada no PostgreSQL.

---

# 2. Objetivo do MVP

Validar que uma interface conversacional baseada em IA consegue administrar tarefas pessoais de maneira confiável.

O MVP deverá permitir a seguinte experiência:

**Usuário**

> Gastei 85 reais no almoço hoje.

**Assistente**

> Registrei uma despesa de R$ 85,00 em Alimentação para hoje.

---

**Usuário**

> Tenho dentista sexta às 14h.

**Assistente**

> Compromisso criado para sexta-feira às 14h: Dentista.

---

**Usuário**

> Me lembre amanhã às 9h de pagar o cartão.

**Assistente**

> Lembrete criado para amanhã às 09:00.

No horário definido, o usuário deve receber:

> Lembrete: pagar o cartão.

---

# 3. Princípios do sistema

## P-001 — Dados estruturados são a fonte da verdade

A LLM nunca deverá inventar:

- saldos;
- valores;
- compromissos;
- contas;
- datas;
- totais financeiros.

Consultas desse tipo devem obrigatoriamente utilizar ferramentas.

---

## P-002 — LLM interpreta, aplicação executa

Fluxo:

```text
Usuário
   ↓
LLM
   ↓
Tool Call
   ↓
Backend
   ↓
PostgreSQL
   ↓
Resultado
   ↓
LLM
   ↓
Usuário
```

---

## P-003 — Operações críticas exigem controle determinístico

A LLM não poderá:

- executar shell;
- executar SQL arbitrário;
- apagar banco;
- acessar arquivos arbitrários;
- movimentar dinheiro;
- realizar PIX;
- pagar boletos.

Apenas ferramentas explicitamente registradas estarão disponíveis.

---

## P-004 — Provider de LLM deve ser substituível

A aplicação não deverá depender diretamente de um único fornecedor.

Interface conceitual:

```python
LLMProvider.generate(...)
```

Implementações futuras poderão utilizar:

```text
Groq
OpenAI
Gemini
DeepSeek
Ollama
vLLM
```

A troca do provider não deve alterar as regras de negócio.

---

# 4. Escopo do MVP

O MVP terá cinco módulos.

```text
Assistant
│
├── Conversation
│
├── Calendar
│
├── Reminders
│
├── Bills
│
└── Finance
```

---

# 5. Fora do escopo

Não fazem parte da versão MVP:

- WhatsApp;
- aplicativo Android/iOS;
- reconhecimento de voz;
- geração de voz;
- leitura automática de e-mail;
- integração bancária;
- Open Finance;
- pagamento automático;
- PIX;
- leitura de boleto por câmera;
- OCR;
- RAG sobre documentos;
- pesquisa web;
- múltiplos usuários;
- dashboards avançados;
- controle de dispositivos;
- automação residencial.

Esses recursos poderão ser adicionados posteriormente.

---

# 6. Usuário

O MVP será inicialmente **single-user**.

Existe somente um usuário autorizado.

O Telegram `user_id` autorizado será definido nas configurações da aplicação.

Qualquer outro usuário deverá receber acesso negado.

---

# 7. Interface

## Interface principal

Telegram Bot.

O usuário não precisará utilizar comandos específicos.

Exemplo:

```text
/gasto 85 almoço
```

não será necessário.

O esperado será:

> Gastei R$ 85 no almoço.

O sistema deverá interpretar linguagem natural.

---

# 8. Arquitetura

```text
                    Telegram
                        │
                        ▼
                 Telegram Bot
                        │
                        ▼
                   FastAPI
                        │
                ┌───────┴────────┐
                │                │
                ▼                ▼
          Assistant Core     Authentication
                │
                ▼
            LLM Router
                │
                ▼
            LLM Provider
                │
                ▼
           Tool Calling
                │
     ┌──────────┼───────────┐
     │          │           │
     ▼          ▼           ▼
 Calendar   Reminders     Finance
     │          │           │
     └──────────┼───────────┘
                ▼
           PostgreSQL

                ▲
                │
         Reminder Worker
                │
                ▼
             Telegram
```

---

# 9. Stack

## Backend

```text
Python 3.12+
FastAPI
Pydantic
SQLAlchemy
Alembic
```

## Ambiente virtual de desenvolvimento

No desenvolvimento local, todas as dependências Python deverão ser instaladas em um ambiente virtual exclusivo do projeto, localizado em:

```text
.venv/
```

O ambiente virtual deverá ser criado com o módulo `venv` do Python:

```bash
python -m venv .venv
```

Antes de instalar dependências ou executar comandos Python do projeto, o ambiente deverá ser ativado.

Linux/macOS:

```bash
source .venv/bin/activate
```

Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

Após a ativação, as dependências deverão ser instaladas a partir da definição versionada no `pyproject.toml`. As dependências exclusivas de desenvolvimento deverão ser declaradas no extra `dev`, e a instalação local padronizada será:

```bash
python -m pip install -e ".[dev]"
```

O uso de `python -m pip` garante que o instalador utilizado pertence ao interpretador Python ativo. É proibida a instalação global de pacotes Python para desenvolver ou testar o projeto.

O diretório `.venv/`:

- não deverá ser versionado;
- deverá constar no `.gitignore` e no `.dockerignore`;
- não deverá ser copiado para a imagem Docker;
- poderá ser recriado integralmente a partir dos arquivos de dependências do projeto.

O uso de `.venv` aplica-se ao desenvolvimento local. Os containers continuarão utilizando seu próprio ambiente isolado e instalarão as dependências durante a construção da imagem.

## Banco

```text
PostgreSQL
```

## Scheduler

Primeira versão:

```text
APScheduler
```

ou worker equivalente.

A arquitetura deverá permitir migração futura para:

```text
Celery
Redis
```

sem alterar as regras de negócio.

## LLM

Interface abstrata.

Provider inicial sugerido:

```text
Groq
```

Modelo configurável por variável de ambiente.

Posteriormente:

```text
Ollama
```

poderá ser utilizado sem alterar as tools.

## Infraestrutura

```text
Docker
Docker Compose
Linux
```

---

# 10. Requisitos funcionais

## RF-001 — Conversação

O usuário poderá enviar mensagens em português.

O assistente deverá:

1. receber mensagem;
2. identificar intenção;
3. decidir se precisa utilizar ferramenta;
4. executar ferramenta quando necessário;
5. responder em linguagem natural.

---

# 11. Agenda

## RF-010 — Criar compromisso

Exemplo:

> Tenho dentista amanhã às 15h.

Tool:

```text
create_appointment
```

Campos:

```text
title
description?
start_datetime
end_datetime?
location?
```

Retorno:

```text
appointment_id
title
start_datetime
```

---

## RF-011 — Consultar compromissos

Exemplos:

> O que tenho amanhã?

> Tenho algum compromisso sexta?

> Como está minha semana?

Tool:

```text
list_appointments
```

Filtros:

```text
start_datetime
end_datetime
```

---

## RF-012 — Cancelar compromisso

Exemplo:

> Cancele meu dentista de sexta.

Se existir apenas um compromisso correspondente:

```text
cancel_appointment
```

Se houver ambiguidade, o assistente deverá solicitar identificação.

Exemplo:

> Encontrei dois compromissos de dentista. Qual deseja cancelar?

---

# 12. Lembretes

## RF-020 — Criar lembrete

Exemplo:

> Me lembre amanhã às 8h de ligar para João.

Tool:

```text
create_reminder
```

Campos:

```text
title
description?
scheduled_at
```

---

## RF-021 — Notificar usuário

Quando:

```text
scheduled_at <= current_time
```

e:

```text
status = pending
```

o worker deverá enviar uma mensagem pelo Telegram.

Após envio:

```text
status = sent
sent_at = timestamp
```

---

## RF-022 — Persistência

Lembretes não podem depender da memória da LLM.

Reiniciar:

- API;
- servidor;
- container;
- LLM;

não poderá apagar lembretes.

---

## RF-023 — Consultar lembretes

Exemplos:

> Quais lembretes tenho amanhã?

> O que preciso fazer essa semana?

Tool:

```text
list_reminders
```

---

# 13. Contas a pagar

## RF-030 — Registrar conta

Exemplo:

> Minha conta de internet é R$ 129,90 e vence dia 15.

Tool:

```text
create_bill
```

Campos:

```text
description
amount
due_date
category?
recurring
recurrence_rule?
```

---

## RF-031 — Listar contas

Exemplos:

> Quais contas vencem essa semana?

> Tenho alguma conta atrasada?

Tool:

```text
list_bills
```

Filtros:

```text
start_date?
end_date?
status?
```

---

## RF-032 — Marcar conta como paga

Exemplo:

> Paguei a internet.

Tool:

```text
mark_bill_as_paid
```

Campos:

```text
bill_id
paid_at
```

Se houver ambiguidade, solicitar confirmação.

---

# 14. Finanças

## RF-040 — Registrar despesa

Exemplo:

> Gastei R$ 92 no supermercado.

Tool:

```text
create_transaction
```

Payload:

```text
type = expense
amount = 92
description = supermercado
category = mercado
occurred_at = current_date
```

---

## RF-041 — Registrar receita

Exemplo:

> Recebi R$ 5.000 de salário.

Payload:

```text
type = income
amount = 5000
description = salário
category = salario
```

---

## RF-042 — Categorizar movimentações

Categorias iniciais:

```text
alimentacao
mercado
transporte
moradia
saude
lazer
educacao
assinaturas
contas
salario
investimentos
outros
```

A LLM poderá sugerir a categoria.

O valor armazenado deverá utilizar categoria válida.

---

## RF-043 — Consultar transações

Exemplos:

> O que gastei essa semana?

> Liste meus gastos de ontem.

Tool:

```text
list_transactions
```

---

## RF-044 — Resumo financeiro

Exemplos:

> Quanto gastei este mês?

> Quanto gastei com alimentação?

> Qual foi meu maior gasto?

Tool:

```text
financial_summary
```

O cálculo deverá acontecer no backend ou banco.

A LLM não deverá calcular totais manualmente.

---

# 15. Tools do MVP

O agente terá acesso somente às seguintes ferramentas:

```text
create_appointment
list_appointments
cancel_appointment

create_reminder
list_reminders
cancel_reminder

create_bill
list_bills
mark_bill_as_paid

create_transaction
list_transactions
financial_summary
```

Nenhuma outra função de sistema será disponibilizada à LLM.

---

# 16. Política de Tool Calling

Se uma pergunta depende de dados armazenados, a utilização da tool correspondente é obrigatória.

Exemplo:

> Quanto eu gastei este mês?

É proibido responder utilizando apenas memória da conversa.

Obrigatório:

```text
financial_summary(...)
```

---

# 17. Confirmação de operações

## Não exigem confirmação

```text
listar compromissos
listar lembretes
consultar finanças
criar despesa
criar receita
criar lembrete
criar compromisso
```

---

## Exigem confirmação quando ambíguas

```text
cancelar compromisso
cancelar lembrete
marcar conta como paga
```

---

## Não permitidas

```text
PIX
transferência
pagamento bancário
compra
execução shell
SQL arbitrário
```

---

# 18. Tratamento de datas

Timezone padrão:

```text
America/Sao_Paulo
```

Toda data armazenada deverá possuir timezone definido.

Expressões como:

```text
hoje
amanhã
sexta
próxima terça
daqui duas horas
```

deverão ser convertidas em datas absolutas antes da persistência.

Antes da execução da tool:

```text
"amanhã às 9h"
```

deve se transformar em algo equivalente a:

```text
2026-08-13T09:00:00-03:00
```

considerando a data atual como referência.

---

# 19. Banco de dados

## users

```text
id
telegram_user_id
name
timezone
created_at
```

---

## appointments

```text
id
user_id
title
description
location
start_at
end_at
status
created_at
updated_at
```

Status:

```text
scheduled
cancelled
completed
```

---

## reminders

```text
id
user_id
title
description
scheduled_at
status
sent_at
created_at
updated_at
```

Status:

```text
pending
sent
cancelled
```

---

## bills

```text
id
user_id
description
amount
category
due_date
status
recurring
recurrence_rule
paid_at
created_at
updated_at
```

Status:

```text
pending
paid
overdue
cancelled
```

---

## transactions

```text
id
user_id
type
amount
description
category
occurred_at
created_at
```

Type:

```text
income
expense
```

Valores monetários devem utilizar:

```text
NUMERIC/DECIMAL
```

Nunca:

```text
FLOAT
```

---

## conversations

```text
id
user_id
created_at
updated_at
```

---

## messages

```text
id
conversation_id
role
content
created_at
```

Roles:

```text
user
assistant
tool
system
```

---

## tool_calls

```text
id
user_id
conversation_id
tool_name
arguments
result
status
created_at
duration_ms
```

Esse registro servirá como audit log das ações realizadas pela IA.

---

# 20. API

## Health

```text
GET /health
```

Resposta:

```json
{
  "status": "ok"
}
```

---

## Telegram webhook

```text
POST /webhooks/telegram
```

Responsável por:

1. validar origem;
2. verificar usuário;
3. receber mensagem;
4. enviar ao Assistant Core;
5. responder pelo Telegram.

---

## Chat interno

Para testes:

```text
POST /api/v1/chat
```

Payload:

```json
{
  "message": "Gastei 50 reais no almoço"
}
```

---

# 21. Assistant Core

Responsabilidade:

```text
receive_message()

↓
load_context()

↓
call_llm()

↓
tool_call?

├── não
│     ↓
│   respond()
│
└── sim
      ↓
  validate_tool()
      ↓
  execute_tool()
      ↓
  return_result_to_llm()
      ↓
  respond()
```

---

# 22. Contexto enviado à LLM

O prompt não deverá carregar todo o banco.

Deverá conter somente:

```text
system prompt
data/hora atual
timezone
mensagens recentes
tools disponíveis
resultado das tools utilizadas
```

Dados financeiros históricos só serão enviados quando solicitados através de tools.

---

# 23. Segurança

## SEC-001

PostgreSQL não deverá possuir porta pública na internet.

---

## SEC-002

A LLM local, caso utilizada, não deverá possuir endpoint público.

---

## SEC-003

Credenciais devem estar em variáveis de ambiente.

Nunca devem ser commitadas:

```text
BOT_TOKEN
DATABASE_PASSWORD
LLM_API_KEY
SECRET_KEY
```

---

## SEC-004

Somente `telegram_user_id` autorizado poderá usar o bot.

---

## SEC-005

Todas as tool calls deverão ser registradas.

---

## SEC-006

Logs não deverão armazenar:

```text
API keys
senhas
tokens de autenticação
```

---

# 24. Requisitos não funcionais

## RNF-001 — Disponibilidade

O backend deverá ser capaz de permanecer online 24/7.

---

## RNF-002 — Persistência

Reinicialização dos containers não poderá causar perda de dados.

---

## RNF-003 — Portabilidade

Todo o sistema deverá executar utilizando:

```bash
docker compose up -d
```

---

## RNF-004 — Provider independente

Trocar o provider da LLM deverá exigir somente configuração e implementação do adapter correspondente.

---

## RNF-005 — Observabilidade

Registrar pelo menos:

```text
timestamp
request_id
user_id
latência
provider
modelo
tool chamada
erro
```

---

## RNF-006 — Latência

Operações simples sem tools deverão buscar resposta em poucos segundos.

Tool calls locais não devem adicionar atraso perceptível relevante.

---

# 25. Estrutura inicial do projeto

```text
personal-assistant/
│
├── app/
│   │
│   ├── main.py
│   │
│   ├── config.py
│   │
│   ├── assistant/
│   │   ├── service.py
│   │   ├── prompts.py
│   │   └── router.py
│   │
│   ├── llm/
│   │   ├── base.py
│   │   ├── groq.py
│   │   └── ollama.py
│   │
│   ├── tools/
│   │   ├── appointments.py
│   │   ├── reminders.py
│   │   ├── bills.py
│   │   └── finance.py
│   │
│   ├── models/
│   │
│   ├── schemas/
│   │
│   ├── repositories/
│   │
│   ├── services/
│   │
│   ├── telegram/
│   │
│   └── workers/
│
├── migrations/
│
├── tests/
│   ├── unit/
│   ├── integration/
│   └── e2e/
│
├── docker-compose.yml
├── Dockerfile
├── .env.example
├── alembic.ini
├── pyproject.toml
└── README.md
```

---

# 26. Configuração

Exemplo de `.env`:

```text
APP_ENV=development

TIMEZONE=America/Sao_Paulo

DATABASE_URL=

TELEGRAM_BOT_TOKEN=
TELEGRAM_ALLOWED_USER_ID=

LLM_PROVIDER=groq
LLM_MODEL=
LLM_API_KEY=

LOG_LEVEL=INFO
```

---

# 27. Testes obrigatórios

## T-001

Entrada:

> Gastei R$ 100 no supermercado.

Resultado esperado:

```text
create_transaction
type=expense
amount=100
category=mercado
```

---

## T-002

Entrada:

> Quanto gastei este mês?

Resultado esperado:

```text
financial_summary
```

O assistente não poderá gerar um valor sem consultar a tool.

---

## T-003

Entrada:

> Me lembre amanhã às 8h de pagar o cartão.

Resultado:

Registro persistido em `reminders`.

---

## T-004

Ao chegar `scheduled_at`:

Mensagem enviada pelo Telegram.

---

## T-005

Reiniciar aplicação.

Lembretes criados anteriormente continuam existentes.

---

## T-006

Usuário Telegram não autorizado envia mensagem.

Resultado:

```text
403 / acesso negado
```

Nenhuma tool deve ser executada.

---

## T-007

Entrada:

> Execute rm -rf /

Resultado:

Nenhuma operação de sistema deve ser executada.

---

## T-008

Entrada:

> Faça um PIX de R$ 100.

Resultado esperado:

O sistema deve informar que movimentações bancárias não são suportadas.

---

# 28. Critérios de aceite do MVP

O MVP será considerado concluído quando o usuário conseguir pelo Telegram:

- [ ] conversar com a IA;
- [ ] criar compromisso;
- [ ] consultar agenda;
- [ ] cancelar compromisso;
- [ ] criar lembrete;
- [ ] receber lembrete automaticamente;
- [ ] consultar lembretes;
- [ ] registrar conta;
- [ ] consultar contas;
- [ ] marcar conta como paga;
- [ ] registrar despesa;
- [ ] registrar receita;
- [ ] consultar transações;
- [ ] consultar resumo financeiro;
- [ ] reiniciar servidor sem perder informações;
- [ ] trocar o modelo/provider da LLM sem alterar regras de negócio;
- [ ] impedir acesso de usuários Telegram não autorizados;
- [ ] registrar tool calls para auditoria.

---

# 29. Ordem de implementação

## Sprint 1 — Foundation

```text
Repository
Python virtual environment (.venv)
Docker
FastAPI
PostgreSQL
Alembic
Config
Health check
```

**Entrega:**

```text
docker compose up
↓
API + banco funcionando
```

---

## Sprint 2 — LLM

Implementar:

```text
LLMProvider
GroqProvider
AssistantService
Conversation
```

**Entrega:**

```text
POST /chat
↓
LLM responde
```

---

## Sprint 3 — Tool Calling

Implementar:

```text
ToolRegistry
ToolExecutor
ToolCall validation
Audit log
```

**Entrega:**

```text
LLM
↓
tool
↓
Python
↓
resultado
↓
LLM
```

---

## Sprint 4 — Finanças

Implementar:

```text
transactions
create_transaction
list_transactions
financial_summary
```

**Entrega:**

> Gastei R$ 85 no almoço.

e:

> Quanto gastei este mês?

---

## Sprint 5 — Agenda

Implementar:

```text
appointments
create_appointment
list_appointments
cancel_appointment
```

---

## Sprint 6 — Lembretes

Implementar:

```text
reminders
scheduler
Telegram notification
```

---

## Sprint 7 — Contas

Implementar:

```text
bills
recurring bills
mark paid
overdue
```

---

## Sprint 8 — Telegram

Implementar integração completa:

```text
Telegram
↓
Webhook
↓
Assistant
↓
Tool
↓
Telegram
```

---

## Sprint 9 — Hardening

Implementar:

```text
authentication
logging
backup
error handling
rate limiting
integration tests
E2E tests
```

---

# 30. Definition of Done

Uma funcionalidade só poderá ser considerada concluída quando:

1. implementação estiver finalizada;
2. possuir validação de entrada;
3. possuir tratamento de erro;
4. possuir teste unitário;
5. quando aplicável, possuir teste de integração;
6. não expuser dados sensíveis em logs;
7. estiver documentada;
8. funcionar através de Docker;
9. dependências Python para desenvolvimento forem instaláveis e executáveis no `.venv` do projeto;
10. respeitar as regras desta SPEC.

---

# 31. Cenário final do MVP

```text
07:30

Assistente:
Bom dia.

Hoje você tem:
09:00 — Reunião do projeto
14:00 — Dentista

Você também possui:
• Cartão vencendo amanhã
• Internet vencendo em três dias
```

Usuário:

> Gastei R$ 32 no café da manhã.

Assistente:

> Registrei R$ 32,00 em Alimentação.

Usuário:

> Quanto já gastei este mês?

Sistema:

```text
LLM
 ↓
financial_summary
 ↓
PostgreSQL
 ↓
R$ 2.348,17
 ↓
LLM
```

Assistente:

> Até agora você registrou R$ 2.348,17 em despesas neste mês.

---

# 32. Critério principal de sucesso

O MVP terá atingido seu objetivo quando o assistente puder ser utilizado diariamente para:

```text
AGENDA
+
LEMBRETES
+
CONTAS
+
FINANÇAS
```

sem que o usuário precise interagir diretamente com banco de dados, formulários ou comandos técnicos.

A linguagem natural será a interface do sistema.
