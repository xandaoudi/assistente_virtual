# Sprint 6 — Lembretes persistentes e entrega confiável

## Objetivo

Implementar o domínio de lembretes do Assistente Virtual Pessoal para criar e
consultar lembretes persistidos, identificar itens vencidos e encaminhar uma
notificação ao usuário por meio de uma fronteira de entrega preparada para
Telegram. O agendamento deve continuar funcionando após reinicializações sem
depender da memória da LLM, da API ou do processo do scheduler.

## Diretriz de código

O código não deverá conter comentários desnecessários. Comentários somente são
aceitos quando explicarem uma decisão, restrição ou comportamento que não possa
ser compreendido com clareza pela estrutura e pela nomenclatura do código.

## Princípios obrigatórios

- Pacotes Python devem ser instalados exclusivamente no `.venv` com `python -m pip`;
- somente `create_reminder` e `list_reminders` recebem handlers de domínio nesta sprint;
- lembretes, status e data de envio são a fonte de verdade no PostgreSQL, nunca na LLM;
- toda data persistida possui timezone e usa `America/Sao_Paulo` como padrão;
- o worker consulta lembrete `pending` com `scheduled_at <= now` antes de notificar;
- somente após entrega confirmada o lembrete passa para `sent` e recebe `sent_at`;
- a entrega deve ser idempotente para evitar duplicidade após reinício ou reexecução;
- o scheduler depende de uma interface de entrega, não do SDK ou webhook do Telegram;
- toda operação é limitada ao usuário do contexto validado da tool;
- allowlist, validação, auditoria, observabilidade e limite de uma tool por solicitação
  da Sprint 3 permanecem em vigor;
- logs e respostas HTTP não expõem credenciais, tokens, prompts ou conteúdo indevido;
- não haverá retry automático inseguro de criação de lembrete nem marcação como enviado.

## Escopo

- Modelo, migration, repositório e serviço de lembretes;
- criação e listagem por intervalo temporal;
- worker de processamento de lembretes vencidos e scheduler substituível;
- contrato de notificação e adapter de teste, preparado para integração Telegram futura;
- persistência de status `pending`, `sent` e `cancelled`;
- testes unitários, PostgreSQL, documentação e validação em Docker.

## Fora do escopo

- Webhook, autenticação de usuário Telegram, bot Telegram completo e recebimento de mensagens;
- cancelamento de lembrete, apesar de a tool permanecer declarada para evolução posterior;
- recorrência, reagendamento, edição, anexos, prioridades e grupos de destinatários;
- push notifications, e-mail, SMS, serviços de fila externos, Celery e Redis;
- contas, agenda, pagamentos, PIX, transferências, shell, SQL arbitrário e compras;
- garantia de entrega por um provedor externo sem confirmação de sucesso do adapter.

---

## Tarefas

### S6-001 — Definir contratos temporais e de lembretes

**Status:** concluída.

**Descrição:** consolidar schemas e tipos internos para validar os dados antes
de persistir ou entregar uma notificação.

**Atividades:**

- [x] Revisar argumentos e resultados de `create_reminder` e `list_reminders`;
- [x] validar título não vazio, descrição opcional, identificador e status permitidos;
- [x] exigir `scheduled_at` timezone-aware e normalizado para `America/Sao_Paulo`;
- [x] validar intervalo cronológico de listagem e serialização dos resultados;
- [x] criar contratos internos para lembrete vencido e mensagem de notificação sem tipos do Telegram.

**Critérios de aceite:**

- [x] Datas sem timezone, títulos inválidos e intervalos invertidos são recusados;
- [x] somente `pending`, `sent` e `cancelled` são persistíveis;
- [x] contratos continuam neutros de provider e de canal de notificação.

**Dependências:** Sprints 3, 4 e 5 concluídas.

---

### S6-002 — Criar modelo `reminders` e migration incremental

**Descrição:** persistir lembretes conforme a seção 19 da SPEC.

**Atividades:**

- [ ] Criar o modelo SQLAlchemy `reminders` com identificador, usuário, título, descrição, agendamento, status, data de envio e timestamps;
- [ ] limitar status a `pending`, `sent` e `cancelled`;
- [ ] usar `DateTime(timezone=True)` para agendamento, envio e timestamps;
- [ ] criar foreign key para `users` e índices para usuário, status e agendamento;
- [ ] gerar migration incremental a partir do head da Sprint 5;
- [ ] validar upgrade em PostgreSQL vazio e sobre o schema anterior, além de downgrade seguro.

**Critérios de aceite:**

- A tabela preserva integridade referencial e os estados obrigatórios;
- lembretes pendentes vencidos são consultáveis com índice adequado;
- a migration não recria nem altera indevidamente tabelas das sprints anteriores.

**Dependências:** S6-001.

---

### S6-003 — Implementar repositório de lembretes com isolamento por usuário

**Descrição:** fornecer persistência, consulta e transições de estado
determinísticas para o domínio.

**Atividades:**

- [x] Criar lembrete associado ao usuário do contexto;
- [x] listar lembretes do usuário por intervalo temporal e status quando aplicável;
- [x] ordenar resultados de forma determinística por agendamento e identificador;
- [x] consultar lembretes pendentes vencidos para processamento pelo worker;
- [x] marcar como enviado somente quando ainda estiver pendente, registrando `sent_at`;
- [x] impedir que usuário distinto consulte ou altere um lembrete fora de seu escopo.

**Critérios de aceite:**

- Listagens não misturam dados de usuários distintos;
- uma transição para `sent` não pode ocorrer duas vezes;
- registros enviados e cancelados não retornam como pendentes vencidos.

**Dependências:** S6-002.

---

### S6-004 — Implementar serviço de lembretes e handlers de tools

**Descrição:** concentrar as regras de criação e consulta e conectá-las às tools
autorizadas da Sprint 3.

**Atividades:**

- [x] Criar serviço para registrar lembrete com agendamento validado;
- [x] listar lembretes por intervalo sem carregar registros fora do contexto;
- [x] converter entidades em `ReminderData` e coleções em `ReminderListResult`;
- [x] implementar handlers para `create_reminder` e `list_reminders`;
- [x] registrar somente os dois handlers de lembrete nas dependências da aplicação;
- [x] manter `cancel_reminder` sem handler até a sprint que implementar seu domínio e confirmação.

**Critérios de aceite:**

- As duas tools executam somente após decisão autorizada;
- criação e listagem retornam dados serializáveis para a LLM;
- nenhuma regra de cancelamento é introduzida antecipadamente.

**Dependências:** S6-003.

---

### S6-005 — Definir porta de entrega e adapter de notificação

**Descrição:** criar uma fronteira para a entrega de lembretes que permita usar
Telegram no futuro sem acoplar o domínio ou scheduler ao SDK externo.

**Atividades:**

- [x] Definir interface assíncrona de notificação com destinatário interno, conteúdo permitido e identificador idempotente;
- [x] implementar adapter de teste controlado sem rede;
- [x] definir resultado estruturado de entrega com sucesso, falha transitória ou falha permanente;
- [x] sanitizar erros do adapter e não registrar token, cabeçalho ou payload bruto;
- [x] preparar configuração sem exigir credenciais Telegram nesta sprint;
- [x] documentar os limites da integração de canal pendente para a Sprint 8.

**Critérios de aceite:**

- Serviço de lembretes e scheduler não importam SDK do Telegram;
- adapter fake permite validar sucesso e falha sem rede;
- uma falha não marca o lembrete como enviado.

**Dependências:** S6-004.

---

### S6-006 — Implementar processamento idempotente de lembretes vencidos

**Descrição:** processar lembretes pendentes no horário devido e registrar a
entrega de modo seguro diante de reinicializações.

**Atividades:**

- [x] Criar serviço ou worker que busque lembretes com `scheduled_at <= now` e status `pending`;
- [x] entregar cada lembrete por meio da porta de notificação;
- [x] efetivar a transição para `sent` somente após resultado de sucesso;
- [x] tratar falhas sem remover ou marcar incorretamente o lembrete;
- [x] proteger o processamento concorrente para que uma mesma execução não gere duas notificações confirmadas;
- [x] registrar observabilidade segura de agendamento, entrega, falha e duração.

**Critérios de aceite:**

- Lembrete vencido é enviado uma vez e recebe `sent_at`;
- lembrete não vencido, cancelado ou enviado não é entregue;
- reiniciar o processo não perde lembretes pendentes persistidos.

**Dependências:** S6-005.

---

### S6-007 — Integrar scheduler à aplicação e ao Docker

**Descrição:** executar periodicamente o processador de lembretes com um ciclo
de vida controlado, preparado para futura migração a worker dedicado.

**Atividades:**

- [x] Adicionar dependência de scheduler no `pyproject.toml` somente no `.venv` e imagem Docker quando necessária;
- [x] configurar APScheduler ou worker equivalente por configuração versionada e intervalo seguro;
- [x] iniciar e encerrar scheduler no lifecycle da aplicação sem duplicar instâncias;
- [x] garantir que o scheduler obtenha sessão de banco por execução e não retenha estado de lembretes em memória;
- [x] permitir desabilitar o scheduler em testes e ambientes sem adapter de notificação;
- [x] atualizar Docker Compose para executar o componente necessário sem expor credenciais.

**Critérios de aceite:**

- O scheduler processa lembretes persistidos após inicialização;
- testes não dependem de tempo real, thread permanente ou rede;
- arquitetura permite mover o processamento para Celery/Redis futuramente sem alterar regras de domínio.

**Dependências:** S6-006.

---

### S6-008 — Integrar o ciclo de lembretes ao Assistant Core e à API

**Descrição:** validar o ciclo completo de conversa, tools reais, PostgreSQL e
resposta final sem alterar o contrato seguro do chat.

**Atividades:**

- [x] Persistir mensagens de tool com resultados de lembrete autorizados;
- [x] auditar chamadas de lembrete com `request_id`, usuário, conversa, status e duração;
- [x] preservar `conversation_id`, `X-Request-ID`, OpenAPI e erros HTTP estáveis;
- [x] validar conversa sem tool, criação e listagem com provider fake;
- [x] manter `cancel_reminder` indisponível e mapear falhas de domínio para respostas seguras;
- [x] não introduzir tool chaining, retry adicional ou dependência do SDK Telegram no Assistant Core.

**Critérios de aceite:**

- Criação e listagem fake percorrem o ciclo completo e geram resposta final persistida;
- falhas não corrompem conversa nem registro de lembrete;
- Assistant Core permanece independente de Gemini e Telegram.

**Dependências:** S6-004 e S6-007.

---

### S6-009 — Documentar operação, segurança e limites dos lembretes

**Descrição:** documentar como configurar, executar e observar os lembretes sem
prometer a integração Telegram completa antes da Sprint 8.

**Atividades:**

- [x] Atualizar README com exemplos de criação, listagem e comportamento após reinicialização;
- [x] documentar timezone padrão, status, processamento de vencidos e idempotência;
- [x] documentar configuração e ativação segura do scheduler;
- [x] explicar que o adapter de entrega é uma fronteira preparada para Telegram, ainda sem webhook ou autenticação final;
- [x] documentar logs, `request_id`, audit log, métricas e respostas de erro seguras;
- [x] registrar limitações de recorrência, cancelamento e canais externos fora do escopo.

**Critérios de aceite:**

- Documentação permite validar o fluxo local sem expor segredos;
- limites operacionais e de integração são explícitos;
- exemplos não dependem de chamada Gemini real.

**Dependências:** S6-008.

---

### S6-010 — Completar testes e validação final da Sprint 6

**Descrição:** validar o domínio de lembretes, processamento e persistência no
`.venv`, PostgreSQL e Docker de forma determinística.

**Atividades:**

- [x] Cobrir schemas, modelo, migration, repositório, serviço, handlers, porta de entrega, processador, scheduler, core e endpoint com testes unitários;
- [x] usar provider, relógio, scheduler e adapter de notificação falsos na suíte padrão, sem rede, credencial ou chamada Gemini real;
- [x] adicionar integrações PostgreSQL para migration, timezone, filtros, estados, isolamento e persistência após reinicialização;
- [x] validar lembrete futuro, vencido, enviado, falha de entrega, cancelado e reprocessamento idempotente;
- [x] validar criação e listagem pelo ciclo completo de tools;
- [ ] executar lint, testes, migrations e Docker Compose a partir de ambiente limpo;
- [x] recriar `.venv` e instalar dependências somente a partir de arquivos versionados;
- [x] revisar todos os itens aplicáveis da Definition of Done.

**Critérios de aceite:**

- Suíte padrão é determinística e não acessa Gemini, Telegram ou rede externa;
- migrations e Docker funcionam em ambiente limpo;
- lembretes, conversas e audit logs persistem após reinicialização;
- um lembrete não é marcado como enviado sem sucesso de entrega;
- nenhuma funcionalidade de contas, pagamentos ou Telegram completo é introduzida como atalho.

**Dependências:** S6-001 a S6-009.

---

## Ordem sugerida de execução

```text
S6-001 → S6-002 → S6-003 → S6-004 → S6-005 → S6-006 → S6-007 → S6-008 → S6-009 → S6-010
```

## Definition of Done da Sprint 6

- [x] Implementação de lembretes e entrega concluída e revisada;
- [x] entradas, datas, intervalos, estados e resultados validados;
- [x] lembretes usam timezone e `America/Sao_Paulo` como padrão de domínio;
- [x] criação, consulta e processamento são isolados por usuário;
- [x] `create_reminder` e `list_reminders` funcionam pelo ciclo seguro de tools;
- [x] lembrete vencido só muda para `sent` após entrega confirmada;
- [x] reprocessamento e reinicialização não causam perda nem duplicidade confirmada;
- [x] scheduler e domínio não dependem do SDK Telegram;
- [x] erros tratados sem exposição de dados sensíveis, SQL ou stack trace;
- [x] audit log e logs possuem correlação sem conteúdo conversacional indevido;
- [x] testes unitários passam sem rede e sem credencial real;
- [ ] testes de integração PostgreSQL passam;
- [ ] migration de `reminders` aplica em banco vazio e sobre a Sprint 5;
- [ ] conversas, tool results e lembretes persistem após reinicialização;
- [x] documentação atualizada com scheduler, limites e exemplos seguros;
- [x] `.venv` recriável a partir dos arquivos versionados, sem instalação global;
- [x] código sem comentários desnecessários;
- [ ] Docker, `GET /health`, OpenAPI e `POST /api/v1/chat` validados;
- [x] nenhuma funcionalidade fora do escopo foi implementada como atalho.
