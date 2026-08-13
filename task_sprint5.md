# Sprint 5 — Agenda persistente e segura

## Objetivo

Implementar o domínio de agenda do Assistente Virtual Pessoal para criar,
consultar e cancelar compromissos com persistência no PostgreSQL. As operações
devem usar as tools seguras da Sprint 3, preservar o isolamento por usuário e
tratar referências ambíguas antes de qualquer cancelamento.

## Diretriz de código

O código não deverá conter comentários desnecessários. Comentários somente são
aceitos quando explicarem uma decisão, restrição ou comportamento que não possa
ser compreendido com clareza pela estrutura e pela nomenclatura do código.

## Princípios obrigatórios

- Pacotes Python devem ser instalados exclusivamente no `.venv` com `python -m pip`;
- somente `create_appointment`, `list_appointments` e `cancel_appointment`
  recebem handlers de domínio nesta sprint;
- toda data persistida possui timezone e usa `America/Sao_Paulo` como padrão;
- expressões temporais devem estar normalizadas em data absoluta antes da tool
  receber argumentos e antes da persistência;
- toda operação é limitada ao usuário do contexto validado da tool;
- cancelamento nunca ocorre por inferência livre da LLM nem por texto ambíguo;
- somente um compromisso identificado de forma segura pode ser cancelado;
- allowlist, validação, auditoria, observabilidade e limite de uma tool por
  solicitação da Sprint 3 permanecem em vigor;
- logs, audit log e respostas HTTP não expõem credenciais, prompts ou conteúdo
  conversacional indevido;
- não haverá retry automático que possa duplicar criação ou cancelamento.

## Escopo

- Modelo, migration, repositório e serviço de compromissos;
- criação, listagem por intervalo e cancelamento seguro;
- normalização e validação de datas, intervalos e timezone;
- resolução de referência e tratamento de ambiguidade para cancelamento;
- handlers reais integrados ao `ToolExecutor` e ao ciclo do Assistente;
- testes unitários, PostgreSQL, documentação e validação em Docker.

## Fora do escopo

- Lembretes, notificações, worker, Telegram, contas a pagar e finanças;
- edição, reagendamento, recorrência, convidados, calendários externos e
  integração Google Calendar/ICS;
- disponibilidade, conflito automático de agenda, videoconferência e anexos;
- PIX, transferências, pagamentos, shell, SQL arbitrário e compras;
- autenticação de usuário final e interface gráfica.

---

## Tarefas

### S5-001 — Definir contratos temporais e de compromissos

**Descrição:** consolidar os schemas de agenda para validar dados antes de
qualquer persistência ou efeito.

**Atividades:**

- [ ] Revisar argumentos e resultados de `create_appointment`, `list_appointments` e `cancel_appointment`;
- [ ] validar título não vazio, descrição e local opcionais, intervalo cronológico e identificador de compromisso;
- [ ] exigir `start_datetime` timezone-aware e validar `end_datetime` posterior ao início quando informado;
- [ ] padronizar a conversão de datas para `America/Sao_Paulo` sem aceitar datas relativas no domínio;
- [ ] manter contratos internos neutros de provider e compatíveis com o registry da Sprint 3.

**Critérios de aceite:**

- Datas sem timezone, intervalos invertidos e títulos inválidos são recusados;
- dados de criação e retorno representam apenas campos permitidos pela SPEC;
- a LLM não controla timezone ou identificadores internos arbitrariamente.

**Dependências:** Sprint 3 concluída.

---

### S5-002 — Criar modelo `appointments` e migration incremental

**Descrição:** persistir compromissos conforme a seção 19 da SPEC.

**Atividades:**

- [ ] Criar o modelo SQLAlchemy `appointments` com identificador, usuário, título, descrição, local, início, fim, status e timestamps;
- [ ] limitar status a `scheduled`, `cancelled` e `completed`;
- [ ] usar `DateTime(timezone=True)` para início, fim e timestamps;
- [ ] criar foreign key para `users` e índices para consultas por usuário, status e intervalo temporal;
- [ ] gerar migration incremental a partir do head da Sprint 4;
- [ ] validar upgrade em PostgreSQL vazio e sobre o schema anterior, além de downgrade seguro.

**Critérios de aceite:**

- A tabela preserva integridade referencial e dados temporais com timezone;
- a migration funciona sem recriar as tabelas das sprints anteriores;
- testes validam modelo, constraints e índices.

**Dependências:** S5-001 e Sprint 4 concluída.

---

### S5-003 — Implementar repositório de agenda com isolamento por usuário

**Descrição:** fornecer persistência e consultas determinísticas de compromissos.

**Atividades:**

- [ ] Criar compromisso associado ao usuário do contexto;
- [ ] listar somente compromissos do usuário dentro de um intervalo temporal;
- [ ] ordenar resultados de forma determinística por início e identificador;
- [ ] buscar compromisso por identificador apenas no escopo do usuário;
- [ ] alterar o status para cancelado sem excluir histórico;
- [ ] impedir cancelamento de registro inexistente ou já cancelado com erro controlado.

**Critérios de aceite:**

- Usuários distintos não acessam nem cancelam compromissos uns dos outros;
- listagem retorna somente registros do período solicitado;
- cancelamento preserva o registro para auditoria.

**Dependências:** S5-002.

---

### S5-004 — Implementar serviço de agenda e resolução segura de referência

**Descrição:** concentrar regras de domínio para criação, consulta e identificação
de um compromisso antes do cancelamento.

**Atividades:**

- [ ] Criar serviço para registrar compromisso com dados temporais validados;
- [ ] consultar compromissos por intervalo sem carregar a agenda inteira;
- [ ] resolver uma referência de cancelamento somente para o usuário do contexto;
- [ ] distinguir referência inexistente, única e ambígua no backend;
- [ ] exigir uma seleção explícita e identificador persistido quando houver mais de um candidato;
- [ ] cancelar somente compromisso `scheduled` identificado de forma segura.

**Critérios de aceite:**

- Referência ambígua não altera nenhum compromisso;
- uma referência única produz um identificador seguro para a próxima operação;
- a LLM não decide sozinha qual dos candidatos cancelar.

**Dependências:** S5-003.

---

### S5-005 — Aplicar política de confirmação ao cancelamento de agenda

**Descrição:** integrar a ambiguidade real do domínio à política segura de tools
da Sprint 3, sem permitir confirmação por texto impreciso.

**Atividades:**

- [ ] Revisar o fluxo de `cancel_appointment` para que a política receba o estado de resolução do backend;
- [ ] manter operação pendente quando houver ambiguidade e informar somente opções seguras ao usuário;
- [ ] aceitar `confirmar` ou `confirmo` somente com `conversation_id`, `confirmation_id` e seleção correspondente válidos;
- [ ] garantir que confirmação inválida, expirada, de outra conversa ou de outro usuário não tenha efeito;
- [ ] registrar tentativa, confirmação pendente, sucesso, recusa e falha no audit log;
- [ ] preservar o limite de uma execução persistente por chamada.

**Critérios de aceite:**

- Dois compromissos candidatos permanecem inalterados até a identificação válida;
- confirmação válida não pode cancelar um compromisso diferente do selecionado;
- logs e respostas não expõem argumentos brutos ou detalhes internos.

**Dependências:** S5-004.

---

### S5-006 — Conectar handlers de agenda ao ToolExecutor

**Descrição:** substituir os handlers indisponíveis da Sprint 3 pelos handlers
reais de agenda, sem ampliar a allowlist.

**Atividades:**

- [ ] Implementar handlers para `create_appointment`, `list_appointments` e `cancel_appointment`;
- [ ] converter argumentos já validados em chamadas ao serviço de agenda;
- [ ] converter entidades e listas em `AppointmentData` e `AppointmentListResult`;
- [ ] registrar somente os três handlers de agenda nas dependências da aplicação;
- [ ] preservar execução única, classificação de falhas e resultados JSON da Sprint 3;
- [ ] manter handlers de lembretes e contas indisponíveis.

**Critérios de aceite:**

- Tools de agenda executam somente após decisão autorizada;
- resultados são serializáveis e adequados para retornar à LLM;
- tools de outros domínios não recebem implementação antecipada.

**Dependências:** S5-004 e S5-005.

---

### S5-007 — Integrar o ciclo de agenda ao Assistant Core

**Descrição:** validar o ciclo completo de conversa, tool, PostgreSQL e resposta
final para compromissos.

**Atividades:**

- [ ] Persistir mensagens de tool com resultado de agenda permitido;
- [ ] auditar chamadas de agenda com `request_id`, usuário, conversa, status e duração;
- [ ] preservar resposta final somente após conteúdo válido do provider;
- [ ] garantir que erro de domínio não corrompa a conversa nem gere alteração parcial;
- [ ] manter contexto limitado a mensagens recentes, tools declaradas e resultados autorizados;
- [ ] não introduzir chaining ou retry adicional de tools.

**Critérios de aceite:**

- Criação e listagem fake percorrem o ciclo completo e geram resposta final persistida;
- cancelamento pendente e confirmado segue o fluxo seguro;
- o Assistant Core continua independente do SDK Gemini.

**Dependências:** S5-006.

---

### S5-008 — Proteger e documentar a agenda pela API interna

**Descrição:** manter o contrato de chat seguro e documentar o comportamento de
agenda habilitado nesta sprint.

**Atividades:**

- [ ] Validar `POST /api/v1/chat` para conversa sem tool, criação, listagem, ambiguidade e cancelamento confirmado;
- [ ] preservar `conversation_id`, `confirmation_id`, `X-Request-ID`, OpenAPI e erros HTTP estáveis;
- [ ] verificar observabilidade sem conteúdo conversacional, dados sensíveis ou stack trace;
- [ ] atualizar README com exemplos de criação, consulta, identificação e confirmação de cancelamento;
- [ ] documentar timezone padrão, limites e integrações de calendário que permanecem fora do escopo.

**Critérios de aceite:**

- OpenAPI representa corretamente o fluxo de confirmação;
- respostas HTTP são seguras para dados ou contexto inválidos;
- documentação não promete lembretes, recorrência ou calendários externos.

**Dependências:** S5-007.

---

### S5-009 — Completar testes e validação final da Sprint 5

**Descrição:** validar o domínio de agenda no `.venv`, PostgreSQL e Docker de
forma determinística.

**Atividades:**

- [ ] Cobrir schemas, modelo, migration, repositório, serviço, resolução, política, handlers, core e endpoint com testes unitários;
- [ ] usar provider e tools falsos na suíte padrão, sem rede, credencial ou chamada Gemini real;
- [ ] adicionar integrações PostgreSQL para migration, timezone, filtros, isolamento, cancelamento e persistência após reinicialização;
- [ ] validar criação, listagem por dia e semana, referência única, referência ambígua, confirmação válida e confirmação inválida;
- [ ] validar recusa de data, intervalo, contexto, identificador ou status inválidos antes de qualquer alteração;
- [ ] executar lint, testes, migrations e Docker Compose a partir de ambiente limpo;
- [ ] recriar `.venv` e instalar dependências somente a partir de arquivos versionados;
- [ ] revisar todos os itens aplicáveis da Definition of Done.

**Critérios de aceite:**

- Suíte padrão é determinística e não acessa Gemini real;
- migrations e Docker funcionam em ambiente limpo;
- compromissos, conversas e audit logs persistem após reinicialização;
- cancelamento ambíguo não produz efeito;
- nenhuma funcionalidade de lembretes, contas ou calendários externos é introduzida como atalho.

**Dependências:** S5-001 a S5-008.

---

## Ordem sugerida de execução

```text
S5-001 → S5-002 → S5-003 → S5-004 → S5-005 → S5-006 → S5-007 → S5-008 → S5-009
```

## Definition of Done da Sprint 5

- [ ] Implementação de agenda concluída e revisada;
- [ ] entradas, datas, intervalos, identificadores, resultados e confirmações validados;
- [ ] compromissos usam timezone e `America/Sao_Paulo` como padrão de domínio;
- [ ] criação, consulta e cancelamento são isolados por usuário;
- [ ] `create_appointment`, `list_appointments` e `cancel_appointment` funcionam pelo ciclo seguro de tools;
- [ ] cancelamento ambíguo não ocorre sem identificação e confirmação válidas;
- [ ] erros tratados sem exposição de dados sensíveis, SQL ou stack trace;
- [ ] audit log e logs possuem correlação sem conteúdo conversacional indevido;
- [ ] testes unitários passam sem rede e sem credencial real;
- [ ] testes de integração PostgreSQL passam;
- [ ] migration de `appointments` aplica em banco vazio e sobre a Sprint 4;
- [ ] conversas, tool results e compromissos persistem após reinicialização;
- [ ] documentação atualizada com timezone, limites e exemplos seguros;
- [ ] `.venv` recriável a partir dos arquivos versionados, sem instalação global;
- [ ] código sem comentários desnecessários;
- [ ] Docker, `GET /health`, OpenAPI e `POST /api/v1/chat` validados;
- [ ] nenhuma funcionalidade fora do escopo foi implementada como atalho.
