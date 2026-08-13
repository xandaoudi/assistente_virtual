# Sprint 7 — Contas a pagar persistentes e seguras

## Objetivo

Implementar o domínio de contas a pagar do Assistente Virtual Pessoal para
registrar, consultar e marcar contas como pagas com persistência no PostgreSQL.
O backend é responsável pelos valores, vencimentos, status e recorrência; a LLM
somente interpreta a intenção e utiliza as tools seguras já declaradas.

## Diretriz de código

O código não deverá conter comentários desnecessários. Comentários somente são
aceitos quando explicarem uma decisão, restrição ou comportamento que não possa
ser compreendido com clareza pela estrutura e pela nomenclatura do código.

## Princípios obrigatórios

- Pacotes Python devem ser instalados exclusivamente no `.venv` com `python -m pip`;
- somente `create_bill`, `list_bills` e `mark_bill_as_paid` recebem handlers de domínio nesta sprint;
- valores monetários usam `Decimal` no código e `NUMERIC/DECIMAL` no PostgreSQL, nunca `float`;
- toda conta pertence ao usuário do contexto validado da tool;
- vencimentos e datas de pagamento usam timezone quando forem datetime e são normalizados para `America/Sao_Paulo`;
- status permitidos são somente `pending`, `paid`, `overdue` e `cancelled`;
- contas vencidas são calculadas e atualizadas pelo backend, não pela LLM;
- recorrência é declarativa, validada e persistida; não deve gerar duplicidade em reexecuções;
- marcar uma conta como paga exige identificação segura e confirmação quando houver ambiguidade;
- marcar como pago não executa pagamento bancário, PIX, transferência ou compra;
- allowlist, validação, auditoria, observabilidade e limite de uma tool por solicitação
  da Sprint 3 permanecem em vigor;
- logs, audit log e respostas HTTP não expõem credenciais, prompts, dados financeiros indevidos ou stack trace;
- não haverá retry automático que possa duplicar conta, recorrência ou marcação de pagamento.

## Escopo

- Modelo, migration, repositório e serviço de contas a pagar;
- criação, listagem por data e status, detecção de atraso e marcação como paga;
- regras de recorrência inicial, geração idempotente de próximas ocorrências e transição de status;
- resolução de referência e confirmação segura antes de marcar uma conta como paga;
- handlers reais integrados ao `ToolExecutor` e ao Assistente;
- testes unitários, PostgreSQL, documentação e validação em Docker.

## Fora do escopo

- Processamento de pagamento, PIX, transferência, cartão, boleto, Open Finance e integração bancária;
- cobrança automática, notificação de vencimento, parcelamento, juros, multa, impostos e conversão de moeda;
- edição, exclusão e cancelamento de contas após criação, exceto os estados previstos pela SPEC;
- agenda, lembretes, Telegram, autenticação de usuário final e interface gráfica;
- cálculos ou decisão de pagamento feitos diretamente pela LLM.

---

## Tarefas

### S7-001 — Definir contratos, status e regras de recorrência de contas

**Descrição:** consolidar schemas internos para que valores, vencimentos,
categorias, status e recorrência sejam validados antes da persistência.

**Atividades:**

- [ ] Revisar argumentos e resultados de `create_bill`, `list_bills` e `mark_bill_as_paid`;
- [ ] validar descrição não vazia, valor positivo com `Decimal`, categoria opcional e vencimento válido;
- [ ] definir status permitidos e transições de estado válidas;
- [ ] definir formatos de `recurrence_rule` aceitos no MVP e validar consistência com `recurring`;
- [ ] validar intervalo de listagem, identificador de conta e data de pagamento;
- [ ] manter os contratos neutros de provider e compatíveis com o registry da Sprint 3.

**Critérios de aceite:**

- Valores negativos, `float`, status e regras de recorrência inválidas são recusados;
- uma conta não recorrente não aceita regra de recorrência indevida;
- contratos retornam apenas os dados financeiros permitidos pela SPEC.

**Dependências:** Sprints 3 a 6 concluídas.

---

### S7-002 — Criar modelo `bills` e migration incremental

**Descrição:** persistir contas a pagar conforme a seção 19 da SPEC.

**Atividades:**

- [ ] Criar o modelo SQLAlchemy `bills` com identificador, usuário, descrição, valor, categoria, vencimento, status, recorrência, regra, data de pagamento e timestamps;
- [ ] usar `NUMERIC/DECIMAL` para valor e constraint ou enum para status;
- [ ] criar foreign key para `users` e índices para usuário, vencimento, status e recorrência;
- [ ] representar as regras de recorrência de forma versionável e consultável;
- [ ] gerar migration incremental a partir do head da Sprint 6;
- [ ] validar upgrade em PostgreSQL vazio e sobre o schema anterior, além de downgrade seguro.

**Critérios de aceite:**

- Nenhum valor monetário é armazenado como `FLOAT`;
- a tabela preserva integridade referencial, status e informações de recorrência;
- a migration aplica e reverte sem recriar tabelas de sprints anteriores.

**Dependências:** S7-001.

---

### S7-003 — Implementar repositório de contas com isolamento por usuário

**Descrição:** fornecer persistência e consultas determinísticas que não misturem
contas de usuários distintos.

**Atividades:**

- [ ] Criar conta associada ao usuário do contexto;
- [ ] listar contas por intervalo de vencimento e status quando informados;
- [ ] ordenar resultados por vencimento e identificador de forma determinística;
- [ ] buscar conta por identificador somente no escopo do usuário;
- [ ] atualizar status e data de pagamento de modo atômico;
- [ ] consultar contas recorrentes elegíveis à criação da próxima ocorrência;
- [ ] impedir acesso, alteração ou marcação de conta de outro usuário.

**Critérios de aceite:**

- Listagem e busca são isoladas por usuário;
- alteração não sobrescreve conta já paga de modo inconsistente;
- consultas preservam precisão decimal e ordem estável.

**Dependências:** S7-002.

---

### S7-004 — Implementar serviço de contas e status de vencimento

**Descrição:** concentrar as regras de criação, consulta e atualização de status
no backend.

**Atividades:**

- [ ] Criar serviço para registrar conta pendente com vencimento validado;
- [ ] identificar contas vencidas e atualizar status para `overdue` de modo idempotente;
- [ ] consultar contas por período e status sem carregar registros fora do contexto;
- [ ] preservar contas pagas e canceladas quando atualizar atrasos;
- [ ] marcar como paga apenas conta identificada e ainda elegível;
- [ ] retornar entidades e listas nos contratos `BillData` e `BillListResult`.

**Critérios de aceite:**

- Conta pendente vencida aparece como `overdue`;
- conta paga não volta a `overdue`;
- cálculos de datas e transições de status não dependem da LLM.

**Dependências:** S7-003.

---

### S7-005 — Implementar recorrência idempotente de contas

**Descrição:** gerar a próxima ocorrência de contas recorrentes sem duplicar
lançamentos após reexecução, falha ou reinicialização.

**Atividades:**

- [ ] Implementar serviço de interpretação das regras de recorrência permitidas no MVP;
- [ ] criar próxima ocorrência com descrição, valor, categoria e regra herdados;
- [ ] associar a nova ocorrência à origem ou usar chave de idempotência persistida;
- [ ] impedir geração duplicada para o mesmo período;
- [ ] executar geração com relógio injetável e consultas restritas ao usuário;
- [ ] manter processamento desacoplado para futura evolução a scheduler ou worker dedicado.

**Critérios de aceite:**

- Reprocessar a mesma regra não cria duas contas para o mesmo vencimento;
- recorrência inválida não persiste lançamento parcial;
- contas não recorrentes nunca geram nova ocorrência.

**Dependências:** S7-004.

---

### S7-006 — Aplicar identificação e confirmação segura ao pagamento marcado

**Descrição:** conectar a ambiguidade do domínio à política de confirmação da
Sprint 3, sem executar transação bancária.

**Atividades:**

- [ ] Resolver referência de conta apenas dentro do usuário do contexto;
- [ ] distinguir referência inexistente, única e ambígua no backend;
- [ ] exigir identificador persistido quando houver mais de um candidato;
- [ ] deixar `mark_bill_as_paid` pendente até confirmação explícita e correspondente;
- [ ] aceitar confirmação apenas com `conversation_id`, `confirmation_id` e contexto válidos;
- [ ] registrar tentativa, pendência, sucesso, recusa e falha no audit log;
- [ ] alterar somente o status local da conta e `paid_at`, sem chamar provedor de pagamento.

**Critérios de aceite:**

- Ambiguidade não marca nenhuma conta como paga;
- confirmação inválida ou de outra conversa não produz efeito;
- confirmação válida altera exatamente a conta selecionada.

**Dependências:** S7-004.

---

### S7-007 — Conectar handlers de contas ao ToolExecutor

**Descrição:** substituir os handlers indisponíveis da Sprint 3 por handlers
reais de contas, sem ampliar a allowlist.

**Atividades:**

- [ ] Implementar handlers para `create_bill`, `list_bills` e `mark_bill_as_paid`;
- [ ] converter argumentos já validados em chamadas ao serviço de contas;
- [ ] converter entidades e listas em `BillData` e `BillListResult`;
- [ ] registrar somente os três handlers de contas nas dependências da aplicação;
- [ ] preservar execução única, classificação de falha, audit log e resultados JSON;
- [ ] manter pagamentos bancários e tools fora do escopo sem handler.

**Critérios de aceite:**

- As três tools executam somente após decisão autorizada;
- resultados são serializáveis e próprios para retorno à LLM;
- nenhum handler executa PIX, transferência, compra ou pagamento real.

**Dependências:** S7-005 e S7-006.

---

### S7-008 — Integrar o ciclo de contas ao Assistant Core e à API

**Descrição:** validar o percurso completo de intenção, tool, PostgreSQL e
resposta final para contas a pagar.

**Atividades:**

- [ ] Persistir mensagem de tool com resultado de conta autorizado;
- [ ] auditar chamadas de contas com `request_id`, usuário, conversa, status e duração;
- [ ] preservar resposta textual final somente após conteúdo válido do provider;
- [ ] validar conversa sem tool, criação, listagem, atraso e marcação confirmada com provider fake;
- [ ] mapear falhas de domínio, contexto e confirmação para respostas HTTP controladas;
- [ ] não introduzir chaining, retry adicional ou SDK de pagamento no Assistant Core.

**Critérios de aceite:**

- Criação e listagem fake percorrem o ciclo completo e geram resposta final persistida;
- marcação pendente e confirmada segue a política segura;
- Assistant Core permanece independente de Gemini e de provedores bancários.

**Dependências:** S7-007.

---

### S7-009 — Proteger e documentar contas, recorrência e limites

**Descrição:** documentar a operação financeira habilitada sem dar a entender
que o sistema efetua pagamentos.

**Atividades:**

- [ ] Atualizar README com exemplos de criação, listagem, atraso, recorrência e confirmação de pagamento marcado;
- [ ] documentar status, valores decimais, timezone e regras de recorrência suportadas;
- [ ] explicar que marcar como paga apenas registra estado local e nunca efetua pagamento;
- [ ] documentar `request_id`, audit log, métricas, logs seguros e erros HTTP;
- [ ] listar explicitamente PIX, transferências, pagamentos bancários e compras como indisponíveis.

**Critérios de aceite:**

- Documentação permite validar o fluxo local sem expor segredos;
- limites de recorrência e pagamento são explícitos;
- exemplos não exigem Gemini real nem integração bancária.

**Dependências:** S7-008.

---

### S7-010 — Completar testes e validação final da Sprint 7

**Descrição:** validar o domínio de contas a pagar no `.venv`, PostgreSQL e
Docker de forma determinística.

**Atividades:**

- [ ] Cobrir schemas, modelo, migration, repositório, serviço, recorrência, resolução, política, handlers, core e endpoint com testes unitários;
- [ ] usar provider, relógio, scheduler e tools falsos na suíte padrão, sem rede, credencial ou chamada Gemini real;
- [ ] adicionar integrações PostgreSQL para migration, precisão decimal, filtros, status, recorrência, isolamento e persistência após reinicialização;
- [ ] validar criação, listagem por período e status, atraso, pagamento marcado, ambiguidade, confirmação válida e inválida;
- [ ] validar reprocessamento idempotente de recorrência e recusa de dados inválidos antes de persistir;
- [ ] executar lint, testes, migrations e Docker Compose a partir de ambiente limpo;
- [ ] recriar `.venv` e instalar dependências somente a partir de arquivos versionados;
- [ ] revisar todos os itens aplicáveis da Definition of Done.

**Critérios de aceite:**

- Suíte padrão é determinística e não acessa Gemini, banco externo ou rede externa;
- migrations e Docker funcionam em ambiente limpo;
- contas, recorrências, conversas e audit logs persistem após reinicialização;
- valores usam precisão decimal e dados são isolados por usuário;
- nenhuma integração de pagamento, PIX ou transferência é implementada como atalho.

**Dependências:** S7-001 a S7-009.

---

## Ordem sugerida de execução

```text
S7-001 → S7-002 → S7-003 → S7-004 → S7-005 → S7-006 → S7-007 → S7-008 → S7-009 → S7-010
```

## Definition of Done da Sprint 7

- [ ] Implementação de contas e recorrência concluída e revisada;
- [ ] entradas, valores, vencimentos, status, recorrências, identificadores e confirmações validados;
- [ ] valores monetários usam `Decimal` e `NUMERIC/DECIMAL`, sem `float`;
- [ ] contas, consultas e transições são isoladas por usuário;
- [ ] `create_bill`, `list_bills` e `mark_bill_as_paid` funcionam pelo ciclo seguro de tools;
- [ ] contas atrasadas são atualizadas pelo backend sem alterar contas pagas ou canceladas;
- [ ] recorrência é idempotente e não duplica ocorrências após reprocessamento;
- [ ] marcação como paga ambígua não ocorre sem identificação e confirmação válidas;
- [ ] marcação como paga não executa PIX, transferência, pagamento bancário ou compra;
- [ ] erros tratados sem exposição de dados sensíveis, SQL ou stack trace;
- [ ] audit log e logs possuem correlação sem conteúdo financeiro indevido;
- [ ] testes unitários passam sem rede e sem credencial real;
- [ ] testes de integração PostgreSQL passam;
- [ ] migration de `bills` aplica em banco vazio e sobre a Sprint 6;
- [ ] conversas, tool results, contas e recorrências persistem após reinicialização;
- [ ] documentação atualizada com recorrência, limites e exemplos seguros;
- [ ] `.venv` recriável a partir dos arquivos versionados, sem instalação global;
- [ ] código sem comentários desnecessários;
- [ ] Docker, `GET /health`, OpenAPI e `POST /api/v1/chat` validados;
- [ ] nenhuma funcionalidade fora do escopo foi implementada como atalho.
