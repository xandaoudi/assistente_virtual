# Sprint 3 — Tool Calling seguro e auditável

## Objetivo

Implementar a infraestrutura de tool calling do Assistente Virtual Pessoal para
que a LLM possa solicitar ferramentas declaradas e o backend valide, autorize,
execute e audite cada chamada de modo determinístico. A LLM interpreta a
intenção; somente a aplicação decide quais tools existem e quais efeitos podem
ocorrer.

## Diretriz de código

O código não deverá conter comentários desnecessários. Comentários somente são
aceitos quando explicarem uma decisão, restrição ou comportamento que não possa
ser compreendido com clareza pela estrutura e pela nomenclatura do código.

## Princípios obrigatórios

- Nenhuma função fora do registro explícito poderá ser chamada pela LLM;
- o backend valida nome, argumentos, contexto e política antes da execução;
- a LLM nunca executa shell, SQL arbitrário, PIX, transferência, pagamento ou compra;
- a resposta final continua sendo gerada após o resultado estruturado da tool;
- toda tentativa de tool call é auditada, inclusive recusas e falhas;
- o Assistant Core permanece independente do SDK Gemini;
- pacotes Python devem ser instalados exclusivamente no `.venv` com `python -m pip`;
- logs e respostas HTTP não podem expor chaves, tokens, prompts ou conteúdo sensível indevido;
- retries automáticos não podem duplicar efeitos persistentes.

## Escopo

- Contratos independentes de provider para solicitação e resultado de tools;
- adaptação do Gemini para representar tool calls sem function calling automático;
- registro declarativo, validação e execução controlada de tools;
- persistência e consulta do audit log `tool_calls`;
- integração do ciclo tool call no Assistant Core;
- confirmação explícita para operações ambíguas;
- observabilidade, testes, documentação e validação em Docker.

## Fora do escopo

- Implementação das rules de domínio de agenda, lembretes, contas e finanças;
- Telegram, autenticação de usuário final, PIX, transferência, pagamento bancário e compras;
- execução de shell, SQL arbitrário, pesquisa web, code execution, grounding e tools nativas do Gemini;
- streaming, anexos, RAG e memória semântica;
- retries automáticos de tools com efeito persistente.

---

## Tarefas

### S3-001 — Definir contratos neutros de tool calling

**Descrição:** estender o contrato de LLM para representar uma resposta textual ou uma solicitação estruturada de tool sem importar tipos do SDK no Assistant Core.

**Atividades:**

- [x] Criar tipos Pydantic para definição de tool, chamada, argumentos, resultado e mensagem de resultado;
- [x] permitir identificar uma resposta que solicita tool e uma resposta final textual;
- [x] validar que nome de tool, identificador de chamada e argumentos sejam estruturados e não vazios;
- [x] suportar resultados serializáveis em JSON sem texto livre obrigatório;
- [x] manter compatibilidade com a conversa simples já entregue na Sprint 2;
- [x] impedir que tipos do SDK Gemini atravessem a fronteira `app/llm`.

**Critérios de aceite:**

- O Assistant Core manipula somente contratos internos;
- respostas inválidas de provider são rejeitadas sem persistir resultado de tool;
- testes unitários cobrem contrato textual, tool call e dados inválidos.

**Dependências:** Sprint 2 concluída.

---

### S3-002 — Adaptar o GeminiProvider para tool calling controlado

**Descrição:** converter definições e chamadas de tools entre o contrato interno e o SDK Gemini, sem permitir execução automática pelo SDK.

**Atividades:**

- [x] converter tools registradas em declarações compatíveis com o Gemini dentro de `app/llm`;
- [x] converter uma function call recebida em contrato interno validado;
- [x] converter resultado de tool em mensagem compatível para a continuação da geração;
- [x] desabilitar ou não utilizar mecanismo de execução automática de funções do SDK;
- [x] normalizar chamadas malformadas, bloqueadas, vazias ou não suportadas como erro seguro;
- [x] preservar timeout, sanitização de erros, uso de tokens e metadados de provider existentes.

**Critérios de aceite:**

- Nenhum módulo fora de `app/llm` importa `google.genai`;
- uma chamada de tool fake pode atravessar o adapter sem rede;
- o adapter nunca instancia nem executa uma ferramenta de aplicação.

**Dependências:** S3-001.

---

### S3-003 — Implementar ToolRegistry com allowlist declarativa

**Descrição:** criar a fonte única de verdade para tools permitidas, seus schemas, categorias e políticas.

**Atividades:**

- [x] criar interface/base para tools registradas e metadados declarativos;
- [x] registrar somente as tools listadas na seção 15 da SPEC;
- [x] separar tools de consulta, criação e operação ambígua;
- [x] associar schema de argumentos e schema de resultado a cada tool;
- [x] rejeitar tool desconhecida, duplicada, desabilitada ou fora do allowlist;
- [x] expor ao provider somente as tools liberadas para a Sprint 3;
- [x] não registrar ferramentas de shell, SQL, PIX, transferência, pagamento ou compra.

**Critérios de aceite:**

- O registro é consultável e determinístico;
- tools proibidas não são declaradas para a LLM nem executáveis pelo backend;
- testes cobrem allowlist, duplicidade, schema e rejeições.

**Dependências:** S3-001.

---

### S3-004 — Implementar validação, autorização e política de confirmação

**Descrição:** garantir que uma solicitação da LLM não tenha efeito antes de passar por validação e pela política da SPEC.

**Atividades:**

- [x] validar argumentos com schemas tipados antes de executar a tool;
- [x] validar contexto de usuário e conversa para cada chamada;
- [x] classificar operações como sem confirmação, ambíguas ou proibidas;
- [x] exigir confirmação explícita antes de cancelar compromisso, cancelar lembrete ou marcar conta como paga quando houver ambiguidade;
- [x] criar estado de confirmação pendente ligado à conversa, sem executar a ação antes da resposta do usuário;
- [x] impedir confirmação por texto ambíguo ou por uma nova chamada da LLM;
- [x] produzir erros públicos genéricos e diagnósticos internos seguros.

**Critérios de aceite:**

- Uma tool proibida é recusada antes de qualquer efeito;
- uma operação ambígua permanece pendente até confirmação válida;
- ferramentas de consulta e criações permitidas seguem a política da SPEC;
- testes confirmam que nenhum efeito ocorre em validação ou confirmação falha.

**Dependências:** S3-003.

---

### S3-005 — Criar ToolExecutor e resultados determinísticos

**Descrição:** executar tools autorizadas pelo backend e encapsular êxito, falha ou recusa em resultado estruturado.

**Atividades:**

- [x] criar executor que receba apenas tool validada pelo registro;
- [x] definir resultado estruturado com status, dados permitidos, erro seguro e duração;
- [x] impedir chamadas diretas ao executor fora do fluxo de validação;
- [x] distinguir falha transitória, falha permanente, recusa de política e erro interno;
- [x] garantir uma tentativa por tool call com efeito persistente;
- [x] criar implementações controladas de teste, sem introduzir regras de agenda, lembretes, contas ou finanças.

**Critérios de aceite:**

- O executor nunca recebe uma tool desconhecida;
- resultados são JSON serializável e próprios para retornar à LLM;
- ferramentas com efeito não são repetidas automaticamente;
- testes cobrem êxito, recusa, erro e duração.

**Dependências:** S3-003 e S3-004.

---

### S3-006 — Persistir audit log de tool calls

**Descrição:** implementar `tool_calls` conforme a seção 19 da SPEC para auditar todas as chamadas de tools.

**Atividades:**

- [x] criar modelo SQLAlchemy e migration incremental para `tool_calls`;
- [x] persistir `id`, usuário, conversa, nome, argumentos sanitizados, resultado sanitizado, status, timestamp e duração;
- [x] definir índices e foreign keys para usuário e conversa;
- [x] registrar tentativa, sucesso, falha, recusa e confirmação pendente quando aplicável;
- [x] impedir persistência de API keys, senhas, tokens de autenticação, prompt completo ou dados não permitidos;
- [x] criar repositório para gravação e consulta de auditoria.

**Critérios de aceite:**

- A migration aplica em PostgreSQL vazio e sobre o schema da Sprint 2;
- cada tool call gera um registro auditável mesmo quando recusada;
- testes unitários e de integração validam persistência e sanitização.

**Dependências:** S3-004 e S3-005.

---

### S3-007 — Integrar o ciclo de tools ao Assistant Core

**Descrição:** ampliar `AssistantService` para executar o ciclo LLM → validação → tool → resultado → LLM → resposta final.

**Atividades:**

- [x] passar somente definições permitidas de tools ao provider;
- [x] persistir a mensagem de usuário antes da chamada à LLM;
- [x] detectar tool call, validá-la, registrá-la e executar somente após autorização;
- [x] persistir mensagem de papel `tool` com resultado permitido;
- [x] devolver o resultado estruturado à LLM e obter resposta final em português;
- [x] persistir resposta final apenas após conteúdo válido;
- [x] limitar encadeamento de tools por solicitação e encerrar ciclos inválidos;
- [x] manter contexto limitado a mensagens recentes, tools disponíveis e resultados autorizados;
- [x] preservar o comportamento de conversa sem tool da Sprint 2.

**Critérios de aceite:**

- Uma tool simulada percorre todo o ciclo e produz resposta final persistida;
- falha de tool não corrompe a conversa;
- ausência de tool mantém o fluxo atual;
- o core não possui importação do SDK Gemini.

**Dependências:** S3-002, S3-005 e S3-006.

---

### S3-008 — Expor o fluxo de confirmação e erros pela API interna

**Descrição:** evoluir `POST /api/v1/chat` para comunicar confirmação pendente e resultados seguros, sem expor detalhes internos.

**Atividades:**

- [x] estender schemas de resposta para representar texto final ou confirmação pendente;
- [x] incluir identificador de confirmação quando necessário;
- [x] aceitar confirmação somente no contexto de conversa correspondente;
- [x] mapear recusa de política, argumentos inválidos, tool indisponível e confirmação inválida para respostas HTTP controladas;
- [x] preservar `conversation_id`, `X-Request-ID`, OpenAPI e `GET /health`;
- [x] não retornar argumentos brutos, stack trace, resposta bruta do SDK ou dados sensíveis.

**Critérios de aceite:**

- [x] O contrato aparece corretamente no OpenAPI;
- [x] confirmações válidas e inválidas são cobertas por testes de endpoint;
- [x] respostas HTTP são estáveis e seguras.

**Dependências:** S3-007.

---

### S3-009 — Observabilidade e proteção operacional das tools

**Descrição:** ampliar a observabilidade para o ciclo de tool calling sem registrar dados proibidos.

**Atividades:**

- [x] propagar `request_id` da API até audit log, executor e logs;
- [x] registrar timestamp, usuário interno, conversa, tool, status, duração, classificação de falha e correlação;
- [x] não registrar argumento completo, resultado integral, credenciais ou prompt;
- [x] registrar métricas de chamadas, recusas, confirmações pendentes, duração e falhas;
- [x] diferenciar falha transitória e permanente sem habilitar retry inseguro;
- [x] testar sanitização de erros contendo valor sensível.

**Critérios de aceite:**

- [x] Logs e registros possuem metadados suficientes para diagnóstico;
- [x] valores sensíveis não aparecem em logs nem respostas;
- [x] testes confirmam correlação e sanitização.

**Dependências:** S3-006, S3-007 e S3-008.

---

### S3-010 — Completar testes, documentação e validação final

**Descrição:** validar o comportamento completo da Sprint 3 no `.venv`, PostgreSQL e Docker.

**Atividades:**

- [x] cobrir contratos, adapter, registry, policy, executor, audit log, core e endpoint com testes unitários;
- [x] usar provider e tools falsos em toda a suíte padrão, sem rede ou credencial real;
- [x] adicionar integrações PostgreSQL para migration, audit log, confirmação e persistência do ciclo completo;
- [x] atualizar README com uso seguro de tools, confirmações, limites, erros e observabilidade;
- [x] documentar explicitamente as tools de domínio ainda não implementadas;
- [x] recriar `.venv` e instalar dependências apenas de arquivos versionados;
- [x] executar lint, testes, migrations e Docker Compose em ambiente limpo;
- [x] validar OpenAPI, conversa sem tool, conversa com tool fake, recusa, confirmação e reinicialização com persistência;
- [ ] revisar todos os itens aplicáveis da Definition of Done da SPEC.

**Critérios de aceite:**

- Suíte padrão é determinística e não acessa Gemini real;
- migrations e Docker funcionam a partir de ambiente limpo;
- audit log e conversa persistem após reinicialização;
- nenhuma tool proibida é exposta ou executável;
- não há funcionalidades de domínio da Sprint 4 em diante implementadas como atalho.

**Dependências:** S3-001 a S3-009.

---

## Ordem sugerida de execução

```text
S3-001 ──→ S3-002 ──┐
     └──→ S3-003 ──→ S3-004 ──→ S3-005 ──→ S3-006
                                               │
                                               ▼
                                            S3-007
                                               │
                                               ▼
                                            S3-008
                                               │
                                               ▼
                                            S3-009
                                               │
                                               ▼
                                            S3-010
```

## Definition of Done da Sprint 3

- [x] Implementação concluída e revisada;
- [x] entradas, tool calls, resultados e confirmações validados;
- [x] allowlist impede tools não autorizadas e proibidas;
- [x] erros tratados sem exposição de dados sensíveis;
- [x] testes unitários passam sem rede e sem credencial real;
- [x] testes de integração PostgreSQL passam;
- [x] migration de `tool_calls` aplica em banco vazio e sobre a Sprint 2;
- [x] audit log registra sucesso, falha, recusa e confirmação pendente;
- [x] conversas e mensagens persistem após reinicialização;
- [x] Assistant Core não depende do SDK Gemini;
- [x] logs possuem correlação e metadados, sem credenciais ou conteúdo indevido;
- [x] documentação atualizada;
- [x] `.venv` recriável a partir dos arquivos versionados, sem instalação global;
- [x] código sem comentários desnecessários;
- [x] Docker, `GET /health`, OpenAPI e `POST /api/v1/chat` validados;
- [x] nenhuma funcionalidade fora do escopo foi implementada como atalho.
