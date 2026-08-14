# Sprint 4 — Finanças persistentes e auditáveis

## Objetivo

Implementar o domínio financeiro do Assistente Virtual Pessoal para registrar
receitas e despesas, consultar transações e produzir resumos financeiros por
meio das tools seguras entregues na Sprint 3. Cálculos e persistência devem
ocorrer no backend e no PostgreSQL; a LLM apenas interpreta a intenção e
apresenta a resposta final.

## Diretriz de código

O código não deverá conter comentários desnecessários. Comentários somente são
aceitos quando explicarem uma decisão, restrição ou comportamento que não possa
ser compreendido com clareza pela estrutura e pela nomenclatura do código.

## Princípios obrigatórios

- Pacotes Python devem ser instalados exclusivamente no `.venv` com `python -m pip`;
- somente `create_transaction`, `list_transactions` e `financial_summary` recebem
  handlers de domínio nesta sprint;
- valores monetários usam `Decimal` no código e `NUMERIC/DECIMAL` no PostgreSQL;
- valores monetários nunca usam `float`;
- categorias armazenadas pertencem exclusivamente à lista da SPEC;
- toda transação pertence ao usuário interno autenticado no contexto da tool;
- o backend calcula totais, saldo e filtros; a LLM não calcula valores financeiros;
- tool calls continuam passando por allowlist, validação, auditoria e observabilidade;
- logs, audit log e respostas HTTP não podem expor credenciais, prompts ou dados
  financeiros além do resultado autorizado;
- não haverá retry automático que possa duplicar uma transação persistida.

## Escopo

- Modelo, migration, repositório e serviço de transações financeiras;
- handlers reais de criação, listagem e resumo financeiro;
- validação de categorias, datas, valores e isolamento por usuário;
- integração dos handlers ao `ToolExecutor` e ao `AssistantService`;
- testes unitários, PostgreSQL, documentação e validação em Docker.

## Fora do escopo

- Agenda, compromissos, lembretes, contas a pagar, cobranças recorrentes e Telegram;
- PIX, transferência, pagamento bancário, compra, importação bancária e integrações externas;
- edição, exclusão, conciliação, orçamento, parcelamento, conversão de moeda e relatórios gráficos;
- autenticação de usuário final, paginação pública e interface gráfica;
- cálculos financeiros feitos diretamente pela LLM.

---

## Tarefas

### S4-001 — Definir contratos e categorias financeiras

**Descrição:** consolidar os schemas internos de transação para que a validação
ocorra antes de qualquer persistência ou cálculo.

**Atividades:**

- [x] Declarar os tipos `income` e `expense` e as categorias iniciais da SPEC em uma fonte única;
- [x] validar categoria, descrição não vazia, valor positivo e datas com timezone;
- [x] garantir serialização de valores com `Decimal`, sem conversão para `float`;
- [x] revisar schemas de argumentos e resultados das três tools financeiras;
- [x] manter compatibilidade com os contratos neutros de tool calling da Sprint 3.

**Critérios de aceite:**

- Entradas inválidas são recusadas antes de criar transação;
- categorias fora da allowlist não chegam ao domínio;
- contratos aceitam receita e despesa com valores decimais precisos.

**Dependências:** Sprint 3 concluída.

---

### S4-002 — Criar modelo `transactions` e migration incremental

**Descrição:** persistir transações conforme a seção 19 da SPEC.

**Atividades:**

- [x] Criar o modelo SQLAlchemy `transactions` com identificador, usuário, tipo, valor, descrição, categoria, data de ocorrência e criação;
- [x] usar `NUMERIC/DECIMAL` para `amount`, enum ou constraint para tipo e `DateTime(timezone=True)` para ocorrência;
- [x] criar foreign key para `users`, índices úteis para consultas por usuário, data, tipo e categoria;
- [x] gerar migration incremental a partir do head da Sprint 3;
- [x] garantir upgrade em PostgreSQL vazio e sobre o schema existente;
- [x] garantir downgrade seguro da migration da Sprint 4.

**Critérios de aceite:**

- Nenhum valor monetário é armazenado como `FLOAT`;
- a migration aplica e reverte no PostgreSQL;
- integridade referencial e índices são verificados por testes.

**Dependências:** S4-001.

---

### S4-003 — Implementar repositório de transações com isolamento por usuário

**Descrição:** fornecer operações de persistência e consulta que nunca misturem
dados financeiros de usuários distintos.

**Atividades:**

- [x] Criar transação associada ao usuário do contexto;
- [x] listar transações por intervalo temporal, tipo e categoria quando informados;
- [x] ordenar resultados de forma determinística por ocorrência e identificador;
- [x] criar consultas agregadas de receitas, despesas e saldo no banco;
- [x] limitar todas as consultas ao `user_id` recebido;
- [x] tratar filtros temporais inválidos e dados inexistentes com erros controlados.

**Critérios de aceite:**

- Uma consulta de usuário não retorna transações de outro usuário;
- somas preservam precisão decimal;
- ausência de dados retorna coleção e totais vazios seguros.

**Dependências:** S4-002.

---

### S4-004 — Implementar serviço financeiro e regras de domínio

**Descrição:** concentrar as regras de criação, consulta e resumo antes de
conectar o domínio às tools.

**Atividades:**

- [x] Criar serviço para registrar receita ou despesa validada;
- [x] normalizar e validar limites de intervalo de datas;
- [x] consultar transações usando somente filtros permitidos;
- [x] calcular `income_total`, `expense_total` e `balance` no backend ou PostgreSQL;
- [x] aplicar filtro de categoria ao resumo financeiro;
- [x] manter valores e datas no formato dos contratos de resultado autorizados.

**Critérios de aceite:**

- O resumo não depende de cálculo feito pela LLM;
- receitas, despesas e saldo são corretos para períodos e categorias distintos;
- transações com data timezone-aware permanecem persistidas sem perda de informação.

**Dependências:** S4-003.

---

### S4-005 — Conectar handlers financeiros ao ToolExecutor

**Descrição:** substituir os handlers indisponíveis da Sprint 3 pelos handlers
reais do domínio financeiro, sem ampliar a allowlist.

**Atividades:**

- [x] Implementar handlers para `create_transaction`, `list_transactions` e `financial_summary`;
- [x] converter argumentos validados em chamadas ao serviço financeiro;
- [x] converter entidades e agregados em `TransactionData`, `TransactionListResult` e `FinancialSummaryResult`;
- [x] registrar somente os três handlers financeiros nas dependências da aplicação;
- [x] preservar execução única, classificação de falha e resultados JSON da Sprint 3;
- [x] manter as tools de agenda, lembretes e contas sem handler de domínio.

**Critérios de aceite:**

- As três tools financeiras executam somente após decisão autorizada;
- tools fora do escopo continuam indisponíveis;
- resultados são serializáveis e compatíveis com o retorno à LLM.

**Dependências:** S4-004.

---

### S4-006 — Integrar o ciclo financeiro ao Assistant Core

**Descrição:** validar o percurso completo de uma intenção financeira: LLM,
tool validada, PostgreSQL, resultado estruturado e resposta final.

**Atividades:**

- [x] Garantir que o provider receba somente as definições da allowlist existente;
- [x] persistir mensagem de tool com resultado financeiro autorizado;
- [x] auditar tentativa e resultado das tools financeiras com `request_id`;
- [x] preservar resposta textual final apenas após retorno válido do provider;
- [x] garantir que uma falha de domínio não corrompa a conversa nem crie lançamento parcial;
- [x] não introduzir tool chaining ou retries adicionais.

**Critérios de aceite:**

- Uma despesa fake percorre o ciclo completo e gera resposta final persistida;
- falhas produzem resultado seguro e auditável;
- o Assistant Core continua sem importar o SDK Gemini.

**Dependências:** S4-005.

---

### S4-007 — Proteger dados financeiros e observabilidade

**Descrição:** aplicar às transações as proteções operacionais já estabelecidas
para tools e LLM.

**Atividades:**

- [x] Validar que logs estruturados mantenham correlação, tool, status e duração sem payload financeiro integral;
- [x] manter mensagens de erro HTTP genéricas e sem detalhes internos de banco;
- [x] garantir que audit log de tool use somente argumentos e resultados sanitizados permitidos;
- [x] medir sucesso, erro, recusa e duração pelos mecanismos de observabilidade existentes;
- [x] classificar falhas de persistência sem expor exceções SQL ou credenciais.

**Critérios de aceite:**

- Logs e respostas não exibem credenciais, stack traces ou dados indevidos;
- registros auditáveis preservam correlação suficiente para diagnóstico;
- uma falha de banco é tratada sem criar duplicidade de transação.

**Dependências:** S4-005 e S4-006.

---

### S4-008 — Expor e documentar o uso financeiro pela API interna

**Descrição:** manter o contrato de chat estável e documentar o comportamento
das operações financeiras habilitadas.

**Atividades:**

- [x] Validar `POST /api/v1/chat` para conversa sem tool, criação, listagem e resumo financeiro;
- [x] preservar `conversation_id`, `X-Request-ID`, OpenAPI e mensagens de erro seguras;
- [x] atualizar README com exemplos de despesa, receita, listagem e resumo;
- [x] documentar categorias aceitas, precisão decimal, timezone e limites do escopo;
- [x] documentar que PIX, pagamentos e as tools de outros domínios permanecem indisponíveis.

**Critérios de aceite:**

- O OpenAPI continua válido;
- os exemplos não exigem expor chaves do Gemini;
- documentação não promete funcionalidades fora da Sprint 4.

**Dependências:** S4-006 e S4-007.

---

### S4-009 — Completar testes e validação final da Sprint 4

**Descrição:** validar o domínio financeiro no `.venv`, PostgreSQL e Docker de
forma determinística.

**Atividades:**

- [x] Cobrir schemas, modelo, migration, repositório, serviço, handlers, core e endpoint com testes unitários;
- [x] usar provider e tools falsos na suíte padrão, sem rede, credencial ou chamada Gemini real;
- [x] adicionar integrações PostgreSQL para migration, precisão decimal, filtros, agregações, isolamento por usuário e persistência após reinicialização;
- [x] validar criação de receita e despesa, listagem, resumo por período, resumo por categoria e ausência de dados;
- [x] validar recusa de valor, categoria, data ou contexto inválidos antes de persistir;
- [x] executar lint, testes, migrations e Docker Compose a partir de ambiente limpo;
- [x] recriar `.venv` e instalar dependências somente a partir de arquivos versionados;
- [x] revisar todos os itens aplicáveis da Definition of Done.

**Critérios de aceite:**

- Suíte padrão é determinística e não acessa Gemini real;
- migrations e Docker funcionam em ambiente limpo;
- dados financeiros e conversas persistem após reinicialização;
- cálculos usam precisão decimal e isolamento por usuário;
- nenhuma funcionalidade de agenda, lembretes, contas ou pagamentos é introduzida como atalho.

**Dependências:** S4-001 a S4-008.

---

## Ordem sugerida de execução

```text
S4-001 → S4-002 → S4-003 → S4-004 → S4-005 → S4-006 → S4-007 → S4-008 → S4-009
```

## Definition of Done da Sprint 4

- [x] Implementação financeira concluída e revisada;
- [x] entradas, categorias, valores, datas e resultados validados;
- [x] valores monetários usam `Decimal` e `NUMERIC/DECIMAL`, sem `float`;
- [x] transações, consultas e agregações são isoladas por usuário;
- [x] `create_transaction`, `list_transactions` e `financial_summary` funcionam pelo ciclo seguro de tools;
- [x] a LLM não calcula totais financeiros sem consultar o backend;
- [x] erros tratados sem exposição de dados sensíveis, SQL ou stack trace;
- [x] audit log e logs possuem correlação sem conteúdo financeiro indevido;
- [x] testes unitários passam sem rede e sem credencial real;
- [x] testes de integração PostgreSQL passam;
- [x] migration de `transactions` aplica em banco vazio e sobre a Sprint 3;
- [x] conversas, tool results e transações persistem após reinicialização;
- [x] documentação atualizada com limites e exemplos seguros;
- [x] `.venv` recriável a partir dos arquivos versionados, sem instalação global;
- [x] código sem comentários desnecessários;
- [x] Docker, `GET /health`, OpenAPI e `POST /api/v1/chat` validados;
- [x] nenhuma funcionalidade fora do escopo foi implementada como atalho.
