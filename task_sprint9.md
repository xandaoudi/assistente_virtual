# Sprint 9 — Hardening e validação final do MVP

## Objetivo

Concluir o hardening operacional e de segurança do MVP para que o Assistente
Virtual possa operar pelo Telegram com autenticação de origem e usuário,
tratamento confiável de falhas, observabilidade segura, rate limiting, backup e
restauração verificados, além de testes de integração e ponta a ponta.

## Diretriz de código

O código não deverá conter comentários desnecessários. Comentários somente são
aceitos quando explicarem uma decisão, restrição ou comportamento que não possa
ser compreendido com clareza pela estrutura e pela nomenclatura do código.

## Princípios obrigatórios

- Pacotes Python devem ser instalados exclusivamente no `.venv` com `python -m pip`;
- o MVP permanece single-user e somente o `TELEGRAM_ALLOWED_USER_ID` autorizado usa o bot;
- todo endpoint exposto valida entrada, origem e autorização antes de chamar LLM, tool ou domínio;
- tokens, senhas, chaves, segredos de webhook, prompts e payloads integrais não são versionados, logados ou retornados;
- PostgreSQL, provider LLM e serviços internos não são publicados sem necessidade;
- todas as tool calls continuam auditadas com correlação e sem conteúdo proibido;
- limites de taxa são determinísticos, configuráveis e não causam repetição de efeitos persistentes;
- backup e restauração são operações explícitas, verificáveis e não expõem credenciais em arquivos versionados;
- falhas de provider, banco, Telegram, scheduler e domínio retornam respostas seguras e preservam consistência;
- testes padrão usam doubles e não acessam Gemini, Telegram, rede externa ou credenciais reais;
- nenhuma melhoria de hardening pode ampliar a allowlist, permitir pagamento, PIX, shell ou SQL arbitrário.

## Escopo

- Revisão e reforço de autenticação, autorização e validação de origem do Telegram;
- logging estruturado, métricas, rastreabilidade e sanitização transversal;
- tratamento unificado de erros, timeouts e degradação controlada;
- rate limiting para endpoints internos e webhook;
- procedimento automatizável de backup e restauração PostgreSQL;
- revisão de Docker, configuração, dependências e superfície exposta;
- testes de integração, E2E e validação de critérios do MVP.

## Fora do escopo

- Múltiplos usuários, RBAC, painel administrativo, SSO, OAuth e gestão de contas;
- alta disponibilidade multi-região, replicação, disaster recovery externo e observabilidade SaaS;
- criptografia de aplicação além das proteções fornecidas por ambiente, banco e transporte;
- pagamentos, PIX, transferências, compras, Open Finance, shell, SQL arbitrário e pesquisa web;
- novos domínios de negócio, interface gráfica, aplicativo móvel e outros canais além de Telegram.

---

## Tarefas

### S9-001 — Revisar configuração, autenticação e autorização de borda

**Descrição:** consolidar as proteções de acesso aplicáveis ao MVP single-user e
rejeitar configurações inseguras antes de a aplicação atender requisições.

**Atividades:**

- [ ] revisar validação de `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `TELEGRAM_ALLOWED_USER_ID`, banco e provider;
- [ ] exigir configurações de Telegram completas e seguras quando o canal estiver habilitado;
- [ ] reforçar validação de origem do webhook com comparação segura de segredo;
- [ ] validar chat privado, usuário Telegram autorizado e contexto de conversa antes do Assistant Core;
- [ ] impedir que configuração de desenvolvimento insegura seja usada inadvertidamente em produção;
- [ ] revisar `.env.example`, `.gitignore`, Docker e documentação para garantir que segredos não sejam versionados.

**Critérios de aceite:**

- Token, segredo ausente ou configuração inconsistente impedem habilitação parcial do Telegram;
- update sem origem válida ou de usuário não autorizado não chama LLM, tool, banco de domínio ou Bot API;
- segredos não aparecem em logs, OpenAPI, mensagens de validação ou `repr`.

**Dependências:** Sprint 8 concluída.

---

### S9-002 — Padronizar tratamento de erros e respostas seguras

**Descrição:** uniformizar a tradução de erros técnicos em respostas estáveis
para chat interno, webhook e processamento assíncrono.

**Atividades:**

- [ ] definir taxonomia pública para validação, autenticação, autorização, limite, indisponibilidade, timeout e erro interno;
- [ ] mapear exceções de banco, LLM, Telegram, scheduler, tools e repositórios sem vazar implementação;
- [ ] manter `request_id` em respostas e logs de erro quando aplicável;
- [ ] garantir rollback e fechamento de sessão em falhas de persistência;
- [ ] validar que falha após tool persistente não induz uma nova execução automática;
- [ ] padronizar respostas de webhook para retries seguros e compatíveis com deduplicação.

**Critérios de aceite:**

- Nenhuma resposta HTTP inclui stack trace, SQL, token, prompt ou exceção bruta;
- erros transitórios e permanentes são observáveis e distinguíveis internamente;
- falhas não deixam conversa, update, lembrete ou tool call em estado inconsistente.

**Dependências:** S9-001.

---

### S9-003 — Completar logging estruturado, métricas e correlação

**Descrição:** consolidar observabilidade para API, Telegram, LLM, tools,
domínios, scheduler e backups sem registrar conteúdo proibido.

**Atividades:**

- [ ] padronizar campos de log: timestamp, `request_id`, update, usuário interno, latência, provider, modelo, tool e classificação de falha;
- [ ] propagar correlação entre webhook, conversa, tool calls, entrega Telegram e worker de lembretes;
- [ ] consolidar métricas de requisições, autenticação, rate limiting, LLM, tools, entregas, scheduler e falhas;
- [ ] sanitizar mensagens de erro, cabeçalhos, URLs, argumentos, resultados e payloads antes de logar;
- [ ] garantir nível de log configurável e seguro por ambiente;
- [ ] criar testes de captura de logs e métricas com valores deliberadamente sensíveis.

**Critérios de aceite:**

- Logs permitem diagnosticar uma requisição ponta a ponta por correlação;
- tokens, senhas, chaves, segredos, prompts e payloads integrais não são emitidos;
- métricas não incluem identificadores ou conteúdo pessoal desnecessário.

**Dependências:** S9-002.

---

### S9-004 — Implementar rate limiting seguro e previsível

**Descrição:** proteger webhook e API interna contra excesso de requisições sem
causar duplicidade de processamento ou bloquear o fluxo legítimo.

**Atividades:**

- [ ] definir limites configuráveis por origem e rota para `POST /webhooks/telegram`, `POST /api/v1/chat` e endpoints de saúde quando necessário;
- [ ] usar chave de limitação que não exponha dados pessoais em logs ou métricas;
- [ ] retornar `429` e orientação pública segura quando o limite for excedido;
- [ ] garantir que update Telegram já deduplicado não seja reprocessado por efeito do rate limiting;
- [ ] projetar armazenamento de limites adequado ao processo atual e documentar limitações para múltiplas réplicas;
- [ ] testar janelas, expiração, concorrência, respostas e não execução de LLM/tools após bloqueio.

**Critérios de aceite:**

- Requisição acima do limite recebe `429` antes de efeito persistente;
- limite não vaza chaves, token ou identidade desnecessária;
- comportamento é determinístico e coberto por relógio e armazenamento falsos.

**Dependências:** S9-001 e S9-003.

---

### S9-005 — Reforçar persistência, backup e restauração PostgreSQL

**Descrição:** tornar recuperação de dados operacionalmente verificável sem
incluir senhas ou backups na imagem e no repositório.

**Atividades:**

- [ ] definir formato, destino configurável e política operacional de backup PostgreSQL;
- [ ] fornecer script ou comando versionado para backup usando variáveis de ambiente e cliente PostgreSQL do ambiente correto;
- [ ] fornecer procedimento de restauração em banco isolado, com validação de schema e dados;
- [ ] excluir arquivos de backup e diretórios de dados locais do versionamento e da imagem Docker;
- [ ] documentar retenção, permissões, teste periódico e responsabilidade de armazenamento seguro;
- [ ] automatizar teste de restauração que verifique usuários, conversas, mensagens, tool calls e domínios persistidos sem expor conteúdo sensível.

**Critérios de aceite:**

- Backup e restauração funcionam em PostgreSQL isolado a partir de ambiente limpo;
- reinicialização normal de containers não perde dados persistidos;
- nenhum arquivo versionado contém dump, URL de produção, senha ou token.

**Dependências:** S9-002.

---

### S9-006 — Revisar segurança e portabilidade do Docker

**Descrição:** validar a imagem e o Compose contra exposição desnecessária,
configuração insegura e divergência entre desenvolvimento e produção.

**Atividades:**

- [ ] revisar usuário não privilegiado, permissões, health checks e dependências da imagem;
- [ ] garantir que `.venv`, `.env`, backups, caches e dados locais não sejam copiados para a imagem;
- [ ] revisar portas publicadas e manter PostgreSQL não exposto na stack principal;
- [ ] validar ordem de migrations, API, scheduler e Telegram no lifecycle do Compose;
- [ ] validar reinicialização, volume persistente, health check e recuperação após indisponibilidade de dependência;
- [ ] documentar variáveis obrigatórias, ambiente de produção e procedimentos de deploy seguro.

**Critérios de aceite:**

- `docker compose up -d --build` inicia a stack sem segredos embutidos;
- banco não possui porta pública na configuração principal;
- containers operam com dados persistentes e health checks coerentes.

**Dependências:** S9-005.

---

### S9-007 — Revisar segurança do Assistant Core e das tools

**Descrição:** executar revisão defensiva do fluxo LLM → tool → domínio para
garantir que o crescimento dos domínios não introduziu atalhos proibidos.

**Atividades:**

- [ ] validar allowlist final e garantir que apenas tools da SPEC sejam declaradas e executáveis;
- [ ] verificar que cada tool valida argumentos, contexto, usuário e política antes do handler;
- [ ] revisar confirmações de cancelamento e marcação de conta como paga;
- [ ] validar que resumo financeiro e consultas usam backend ou banco, não cálculos inventados pela LLM;
- [ ] testar tentativas de shell, SQL arbitrário, PIX, transferência, pagamento e compra;
- [ ] revisar limites de contexto, número de tools, retries e sanitização de audit log.

**Critérios de aceite:**

- Nenhuma tool proibida é exposta, auditável como executada ou alcançável por entrada maliciosa;
- operações ambíguas não têm efeito sem confirmação válida;
- toda tool call, inclusive recusa e falha, permanece auditável e correlacionada.

**Dependências:** S9-002 e S9-003.

---

### S9-008 — Criar suíte de integração de componentes reais locais

**Descrição:** ampliar a cobertura contra PostgreSQL e containers locais para
validar as fronteiras entre API, persistência, scheduler e Telegram fake.

**Atividades:**

- [ ] executar migrations do banco vazio até o head e validar downgrade aplicável;
- [ ] testar persistência de conversas, transações, compromissos, lembretes, contas, audit logs e updates Telegram;
- [ ] testar reinicialização de engine, API, scheduler e Compose sem perda de dados;
- [ ] validar webhook autorizado, negado, duplicado, confirmação e entrega de lembrete com adapter fake;
- [ ] validar rate limiting e recuperação após falha de banco, LLM ou adapter;
- [ ] manter toda suíte de integração sem Gemini ou Telegram reais por padrão.

**Critérios de aceite:**

- Integrações passam contra PostgreSQL isolado e Docker limpo;
- migrations e persistência funcionam sobre todos os schemas anteriores;
- falhas controladas não duplicam ferramentas ou notificações.

**Dependências:** S9-004 a S9-007.

---

### S9-009 — Criar cenários E2E determinísticos do MVP

**Descrição:** validar a experiência completa, do update Telegram fake ao
resultado persistido e à mensagem de retorno, usando apenas doubles locais.

**Atividades:**

- [ ] cobrir conversa normal, despesa, receita, consulta e resumo financeiro;
- [ ] cobrir criação, consulta e cancelamento confirmado de compromisso;
- [ ] cobrir criação, consulta e entrega de lembrete após agendamento;
- [ ] cobrir criação, consulta, atraso, recorrência e marcação confirmada de conta;
- [ ] cobrir usuário Telegram não autorizado, update duplicado, entrada de shell e solicitação de PIX;
- [ ] verificar resposta Telegram, conversa, dados de domínio, audit log, correlação e ausência de dados sensíveis;
- [ ] manter relógio, LLM, Bot API e scheduler determinísticos e sem rede.

**Critérios de aceite:**

- Cenários obrigatórios T-001 a T-008 da SPEC são executados ou mapeados por testes E2E;
- fluxo Telegram → Assistant → tool → PostgreSQL → Telegram é validado;
- cenários negativos não executam efeitos proibidos ou duplicados.

**Dependências:** S9-008.

---

### S9-010 — Documentar operação, segurança e resposta a incidentes

**Descrição:** tornar a operação do MVP repetível e segura para desenvolvimento
e produção, sem publicar dados confidenciais.

**Atividades:**

- [ ] atualizar README com pré-requisitos, `.venv`, configuração, Docker, webhook, rate limiting, observabilidade, backup e restauração;
- [ ] documentar rotação de token e segredo, sem registrar valores reais;
- [ ] documentar resposta a falha de LLM, Telegram, banco, scheduler e migration;
- [ ] documentar limites do MVP, responsabilidades de backup e itens deliberadamente fora do escopo;
- [ ] criar checklist de deploy, rollback e verificação pós-deploy;
- [ ] registrar comandos de validação usando somente dependências do `.venv` e ambiente local isolado.

**Critérios de aceite:**

- Um operador consegue configurar, validar, fazer backup e restaurar sem usar instalação Python global;
- documentação não contém segredo, dump, URL privada ou instrução insegura;
- limites de segurança e recuperação são claros.

**Dependências:** S9-005, S9-006 e S9-009.

---

### S9-011 — Executar validação final e encerrar Definition of Done do MVP

**Descrição:** executar a matriz final de qualidade, segurança e operação antes
de considerar o MVP pronto.

**Atividades:**

- [ ] revisar cada critério funcional, de segurança e não funcional da SPEC;
- [ ] executar lint, formatação, testes unitários, integração e E2E no `.venv` recriado a partir de arquivos versionados;
- [ ] executar migrations, backup e restauração em PostgreSQL isolado;
- [ ] executar Docker Compose em ambiente limpo e validar health, OpenAPI, chat e webhook;
- [ ] validar logs, métricas, rate limiting, deduplicação, autorização e tratamento de erros;
- [ ] executar teste real opt-in de Gemini e Telegram somente com credenciais restritas, nunca na suíte padrão;
- [ ] registrar evidências de validação e marcar a Definition of Done aplicável.

**Critérios de aceite:**

- Suíte padrão é determinística e não acessa rede externa nem credenciais reais;
- Docker, migrations, backup/restauração e cenários E2E passam em ambiente limpo;
- critérios de aceite do MVP e T-001 a T-008 da SPEC estão cobertos;
- nenhuma funcionalidade proibida, segredo ou atalho de segurança permanece no produto.

**Dependências:** S9-001 a S9-010.

---

## Ordem sugerida de execução

```text
S9-001 → S9-002 → S9-003 → S9-004 → S9-005 → S9-006 → S9-007 → S9-008 → S9-009 → S9-010 → S9-011
```

## Definition of Done da Sprint 9 e do MVP

- [ ] Autenticação de origem Telegram, autorização single-user e validação de entrada concluídas;
- [ ] segredos ficam somente em variáveis de ambiente e não aparecem em logs, respostas, imagem ou repositório;
- [ ] rate limiting protege chat e webhook sem duplicar efeitos persistentes;
- [ ] erros, timeouts e indisponibilidades possuem respostas públicas estáveis e diagnóstico interno seguro;
- [ ] logs, métricas, audit log e correlação cobrem API, LLM, tools, Telegram, scheduler e domínios sem conteúdo proibido;
- [ ] PostgreSQL não é público na stack principal e dados persistem após reinicialização;
- [ ] backup e restauração foram verificados em ambiente isolado;
- [ ] allowlist, política, confirmação e auditoria impedem ferramentas e operações proibidas;
- [ ] testes unitários, integração e E2E passam sem rede e sem credenciais reais;
- [ ] testes opt-in reais são separados e não rodam por padrão;
- [ ] migrations aplicam em banco vazio e sobre histórico completo;
- [ ] Docker, `GET /health`, OpenAPI, chat interno e webhook Telegram foram validados em ambiente limpo;
- [ ] T-001 a T-008 e os critérios de aceite do MVP da SPEC estão cobertos por validação;
- [ ] README documenta configuração, segurança, operação, backup, restauração e limites;
- [ ] `.venv` é recriável somente a partir de arquivos versionados, sem instalação global;
- [ ] código sem comentários desnecessários;
- [ ] nenhuma funcionalidade fora do escopo foi implementada como atalho.
