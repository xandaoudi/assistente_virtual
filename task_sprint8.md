# Sprint 8 — Integração Telegram segura e persistente

## Objetivo

Implementar a interface Telegram do Assistente Virtual Pessoal para receber
atualizações por webhook, autorizar o único usuário do MVP, encaminhar mensagens
ao Assistant Core e entregar respostas e lembretes pelo Bot API. A integração
deve ser autenticada, idempotente, observável e não pode expor credenciais ou
duplicar efeitos por reentrega de updates.

## Diretriz de código

O código não deverá conter comentários desnecessários. Comentários somente são
aceitos quando explicarem uma decisão, restrição ou comportamento que não possa
ser compreendido com clareza pela estrutura e pela nomenclatura do código.

## Princípios obrigatórios

- Pacotes Python devem ser instalados exclusivamente no `.venv` com `python -m pip`;
- o MVP continua single-user: somente `TELEGRAM_ALLOWED_USER_ID` pode usar o bot;
- token do bot e segredo do webhook ficam somente em variáveis de ambiente como segredos;
- o webhook valida a origem pelo segredo do Telegram antes de processar o payload;
- atualizações são validadas, deduplicadas e persistidas antes ou durante o processamento seguro;
- uma atualização repetida não pode executar tool, criar lançamento ou enviar resposta duas vezes;
- mensagens recebidas são encaminhadas ao `AssistantService`; Telegram não contém regra de negócio;
- respostas, confirmações pendentes e lembretes usam uma porta de entrega e adapter Telegram isolado;
- chamadas ao Bot API usam timeout, erros sanitizados e nenhuma execução de shell, SQL arbitrário ou URL controlada pelo usuário;
- logs, audit logs e respostas HTTP não incluem token, segredo do webhook, payload integral, prompts ou conteúdo indevido;
- falha de entrega não altera indevidamente lembrete, conversa, tool call ou update;
- retries não podem duplicar mensagens confirmadas, tools com efeito persistente ou notificações.

## Escopo

- Configuração segura do Telegram e segredo de webhook;
- schemas internos para updates, mensagens e resultados de entrega;
- endpoint `POST /webhooks/telegram` com validação de origem e autorização;
- deduplicação persistente de updates e processamento idempotente;
- adapter Telegram para envio de mensagens de chat e lembretes;
- integração com Assistant Core, confirmações e scheduler de lembretes;
- observabilidade, testes, documentação e Docker.

## Fora do escopo

- Múltiplos usuários, grupos, canais, tópicos, administração de membros e comandos administrativos;
- arquivos, fotos, voz, vídeo, localização, inline queries, pagamentos Telegram e mini apps;
- long polling, pois o canal oficial desta sprint é webhook;
- PIX, transferências, compras, pagamento bancário, shell, SQL arbitrário, pesquisa web e automação externa;
- interface gráfica, WhatsApp, e-mail, SMS e outros canais;
- funcionalidades de hardening da Sprint 9 que não forem necessárias para a segurança básica do webhook.

---

## Tarefas

### S8-001 — Definir configuração segura e contratos internos do Telegram

**Descrição:** estabelecer a fronteira de configuração e os schemas que isolam
o restante da aplicação do formato e do SDK do Telegram.

**Atividades:**

- [ ] Validar `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USER_ID` e `TELEGRAM_WEBHOOK_SECRET` como segredos ou valores obrigatórios quando Telegram estiver habilitado;
- [ ] adicionar limites configuráveis para tamanho de mensagem, timeout do Bot API e URL pública do webhook quando necessários;
- [ ] manter valores ausentes em ambientes de teste sem inicializar cliente externo;
- [ ] criar schemas Pydantic internos para update, mensagem recebida, destinatário, entrega e falha segura;
- [ ] aceitar somente os tipos de update necessários para mensagem textual privada no MVP;
- [ ] rejeitar payload, identificadores e mensagens inválidas antes de chegar ao Assistant Core.

**Critérios de aceite:**

- Configuração incompleta não inicializa integração parcialmente configurada;
- tokens e segredos não aparecem em `repr`, logs, erros ou OpenAPI;
- contratos internos não exigem tipos de SDK Telegram fora do módulo de integração.

**Dependências:** Sprints 1 a 7 concluídas.

---

### S8-002 — Modelar e persistir deduplicação de updates Telegram

**Descrição:** manter uma fonte de verdade persistente para que reentregas do
webhook não gerem efeitos duplicados.

**Atividades:**

- [ ] Criar modelo de processamento de update com `update_id`, usuário Telegram, chat, status, timestamps e correlação segura;
- [ ] criar migration incremental a partir do head da Sprint 7, com constraint única para `update_id` e índices necessários;
- [ ] criar repositório para registrar, consultar, iniciar, concluir e falhar processamento de update;
- [ ] projetar transições de status idempotentes e seguras para processamento concorrente;
- [ ] persistir somente metadados necessários, sem payload integral, token ou texto sensível indevido;
- [ ] validar upgrade em PostgreSQL vazio e sobre schema da Sprint 7, além de downgrade seguro.

**Critérios de aceite:**

- O mesmo `update_id` não é processado duas vezes;
- reinicializar API ou container não perde a deduplicação;
- migration, unicidade e isolamento são cobertos por testes PostgreSQL.

**Dependências:** S8-001.

---

### S8-003 — Implementar autenticação de origem e autorização single-user

**Descrição:** bloquear chamadas que não tenham origem validada ou não pertençam
ao usuário Telegram autorizado pela configuração.

**Atividades:**

- [ ] validar o cabeçalho de segredo do webhook com comparação segura;
- [ ] validar estrutura mínima de update antes de consultar ou executar serviços internos;
- [ ] permitir somente conversa privada do `telegram_user_id` autorizado;
- [ ] responder com acesso negado controlado a usuário, chat ou tipo de update não permitido;
- [ ] garantir que requisição não autorizada não chame LLM, tool, banco de domínio ou Bot API;
- [ ] registrar somente metadados de segurança e correlação sem token ou corpo integral.

**Critérios de aceite:**

- Update sem segredo válido é recusado antes de qualquer efeito;
- usuário não autorizado recebe `403` e nenhuma tool é executada;
- atualização não textual ou de chat não privado é ignorada ou recusada de modo estável e seguro.

**Dependências:** S8-002.

---

### S8-004 — Implementar adapter Telegram de envio de mensagens

**Descrição:** concretizar a porta de entrega definida na Sprint 6 usando o Bot
API, sem acoplar serviços de domínio ao protocolo externo.

**Atividades:**

- [ ] implementar cliente assíncrono para `sendMessage` com URL fixa do Bot API, token secreto e timeout;
- [ ] aceitar somente `chat_id` derivado de update autorizado ou de destinatário interno validado;
- [ ] converter respostas e falhas do Bot API em resultado interno estruturado;
- [ ] classificar indisponibilidade, timeout, limite e falha permanente sem expor resposta bruta;
- [ ] manter adapter fake para testes sem rede;
- [ ] conectar o adapter à porta de notificação de lembretes da Sprint 6.

**Critérios de aceite:**

- Nenhum módulo de domínio importa cliente ou tipos do Telegram;
- sucesso de entrega retorna identificação segura sem token;
- falha externa não marca lembrete como `sent` nem vaza detalhes do provider.

**Dependências:** S8-001 e S8-003.

---

### S8-005 — Encaminhar mensagens Telegram ao Assistant Core

**Descrição:** implementar o processamento do update autorizado até a resposta
do Assistente e sua entrega de volta ao chat original.

**Atividades:**

- [ ] converter mensagem Telegram autorizada em chamada ao `AssistantService` com `request_id` correlacionado ao update;
- [ ] associar ou recuperar a conversa persistida correspondente ao usuário e chat do Telegram;
- [ ] encaminhar texto normal, resposta final e confirmação pendente sem expor argumentos de tools;
- [ ] entregar a resposta textual ao mesmo chat pelo adapter;
- [ ] persistir conclusão do update somente após processamento e entrega coerentes;
- [ ] tratar erro de LLM, domínio ou entrega com resposta e diagnóstico seguros, sem reexecutar tool persistente.

**Critérios de aceite:**

- Uma mensagem fake completa o fluxo Telegram → Assistant Core → Telegram;
- conversa e audit log preservam correlação do update;
- confirmação pendente retorna `confirmation_id` pelo canal sem executar a operação ambígua.

**Dependências:** S8-004.

---

### S8-006 — Implementar fluxo de confirmação pelo Telegram

**Descrição:** permitir que o usuário autorizado conclua operações ambíguas no
mesmo chat, sem abrir brecha para confirmação imprecisa ou fora de contexto.

**Atividades:**

- [ ] apresentar instrução segura para confirmação pendente sem argumentos brutos ou dados indevidos;
- [ ] correlacionar conversa, usuário Telegram, chat e `confirmation_id` persistido pelo fluxo da Sprint 3;
- [ ] aceitar somente textos explícitos `confirmar` ou `confirmo` no contexto correto;
- [ ] rejeitar confirmação duplicada, inválida, expirada ou recebida de outro chat;
- [ ] entregar o resultado final da confirmação pelo adapter Telegram;
- [ ] garantir que uma atualização repetida não confirme ou execute ferramenta duas vezes.

**Critérios de aceite:**

- Cancelamento de compromisso e marcação de conta seguem a confirmação segura pelo Telegram;
- confirmação inválida não produz alteração de domínio;
- respostas ao usuário não revelam identificadores internos sensíveis nem stack trace.

**Dependências:** S8-005.

---

### S8-007 — Conectar entrega de lembretes ao Telegram

**Descrição:** usar o adapter real como canal de entrega do worker de lembretes
sem alterar as regras de estado da Sprint 6.

**Atividades:**

- [ ] resolver o chat Telegram do usuário autorizado de forma persistida e validada;
- [ ] entregar lembrete vencido pelo adapter Telegram;
- [ ] atualizar `sent` e `sent_at` somente após confirmação de entrega do adapter;
- [ ] manter lembrete pendente e observável quando Telegram falhar;
- [ ] impedir que reexecução do scheduler envie duplicidade confirmada;
- [ ] correlacionar logs de lembrete, entrega e `request_id` quando disponível, sem conteúdo indevido.

**Critérios de aceite:**

- Lembrete persistido é entregue pelo adapter após o horário;
- indisponibilidade do Telegram não perde nem marca lembrete como enviado;
- reinicialização preserva lembrete pendente e sua possibilidade de processamento.

**Dependências:** S8-004 e S8-005.

---

### S8-008 — Expor webhook e configurar Docker de forma segura

**Descrição:** disponibilizar o endpoint interno de webhook e preparar a
operação Docker sem publicar segredos ou abrir superfícies desnecessárias.

**Atividades:**

- [ ] criar `POST /webhooks/telegram` com schema, respostas HTTP controladas e OpenAPI apropriado;
- [ ] garantir que o endpoint responda rapidamente a updates duplicados, ignorados ou já processados;
- [ ] atualizar `.env.example`, README e Docker Compose com variáveis Telegram sem valores reais;
- [ ] manter token, segredo e URLs privadas fora de logs, imagem e versionamento;
- [ ] documentar pré-requisito de URL HTTPS pública e configuração do webhook no Telegram sem imprimir token;
- [ ] preservar `GET /health` e `POST /api/v1/chat` como interfaces internas de desenvolvimento.

**Critérios de aceite:**

- OpenAPI documenta endpoint e respostas sem vazar o segredo de webhook;
- Docker inicia sem Telegram habilitado e exige configuração explícita para ativá-lo;
- PostgreSQL continua sem porta pública na stack principal.

**Dependências:** S8-003 a S8-007.

---

### S8-009 — Implementar observabilidade e tratamento operacional do canal

**Descrição:** registrar informações suficientes para diagnosticar o canal sem
armazenar dados proibidos ou habilitar retries inseguros.

**Atividades:**

- [ ] registrar timestamp, `request_id`, update, usuário interno, chat, status, latência e classificação de falha;
- [ ] medir updates recebidos, autorizados, negados, duplicados, respostas entregues e falhas de entrega;
- [ ] sanitizar erros de HTTP, Telegram e validação para não registrar token, segredo, URL completa ou payload;
- [ ] tratar timeout, rate limit e indisponibilidade com respostas operacionais seguras;
- [ ] garantir que falha após tool persistente seja recuperável sem reexecutar a tool;
- [ ] validar logs estruturados e métricas com doubles de cliente.

**Critérios de aceite:**

- Logs têm correlação suficiente e não exibem credenciais ou conteúdo integral;
- update não autorizado é mensurável sem expor identidade indevida;
- falhas de entrega não induzem duplicação de tools ou lembretes.

**Dependências:** S8-005 a S8-008.

---

### S8-010 — Documentar uso seguro e operação do Telegram

**Descrição:** documentar configuração, deploy, webhook e limites do canal sem
incentivar o compartilhamento de credenciais.

**Atividades:**

- [ ] atualizar README com configuração local de token, usuário permitido e segredo do webhook por `.env`;
- [ ] documentar como registrar webhook HTTPS sem incluir comando ou URL com token;
- [ ] descrever autorização single-user, deduplicação, confirmação, entrega de lembretes e reinicialização;
- [ ] documentar logs, `request_id`, audit log, métricas e respostas de erro seguras;
- [ ] explicar que pagamentos, PIX, múltiplos usuários e mídia continuam fora do escopo;
- [ ] informar como desabilitar Telegram em desenvolvimento e usar `/api/v1/chat` com provider fake.

**Critérios de aceite:**

- Documentação permite operação sem versionar segredo;
- limites e responsabilidades do webhook são claros;
- exemplos não exigem Gemini real para testes automatizados.

**Dependências:** S8-008 e S8-009.

---

### S8-011 — Completar testes e validação final da Sprint 8

**Descrição:** validar a integração Telegram no `.venv`, PostgreSQL e Docker
com doubles e ambiente limpo, sem acessar o Bot API real na suíte padrão.

**Atividades:**

- [ ] cobrir configuração, schemas, autenticação, autorização, deduplicação, repositório, adapter, webhook, confirmações, lembretes, core e observabilidade com testes unitários;
- [ ] usar cliente Telegram, provider, scheduler, relógio e tools falsos na suíte padrão, sem rede, credencial ou chamada Gemini real;
- [ ] adicionar integrações PostgreSQL para migration, unicidade de update, isolamento, conversas, audit log, lembrete e persistência após reinicialização;
- [ ] validar segredo válido e inválido, usuário autorizado e negado, mensagem textual, update duplicado, falha de entrega e recuperação segura;
- [ ] validar conversa, tool fake, confirmação válida e inválida e lembrete vencido pelo fluxo completo;
- [ ] executar lint, testes, migrations e Docker Compose a partir de ambiente limpo;
- [ ] recriar `.venv` e instalar dependências somente a partir de arquivos versionados;
- [ ] executar teste de integração real do Telegram somente opt-in, com token restrito e nunca na suíte padrão;
- [ ] revisar todos os itens aplicáveis da Definition of Done.

**Critérios de aceite:**

- Suíte padrão é determinística e não acessa Gemini, Telegram ou rede externa;
- migrations e Docker funcionam em ambiente limpo;
- updates, conversas, audit logs e lembretes persistem após reinicialização;
- usuário não autorizado não executa LLM, tools ou entrega;
- update repetido não produz efeito ou mensagem duplicada;
- nenhum token, segredo de webhook ou funcionalidade de pagamento é introduzido como atalho.

**Dependências:** S8-001 a S8-010.

---

## Ordem sugerida de execução

```text
S8-001 → S8-002 → S8-003 → S8-004 → S8-005 → S8-006 → S8-007 → S8-008 → S8-009 → S8-010 → S8-011
```

## Definition of Done da Sprint 8

- [ ] Integração Telegram concluída e revisada;
- [ ] configuração, update, origem, usuário, chat, mensagens e confirmações validados;
- [ ] token e segredo do webhook permanecem somente em variáveis de ambiente e não aparecem em logs ou respostas;
- [ ] somente `TELEGRAM_ALLOWED_USER_ID` utiliza o bot;
- [ ] updates repetidos são deduplicados persistentemente e não repetem efeitos;
- [ ] Telegram encaminha mensagens ao ciclo seguro do Assistant Core e devolve resposta ao chat correto;
- [ ] confirmação de operação ambígua respeita usuário, conversa, chat e identificador válido;
- [ ] lembrete só é marcado como enviado após sucesso confirmado do adapter Telegram;
- [ ] falhas de HTTP ou Telegram são tratadas sem exposição de dados sensíveis ou stack trace;
- [ ] logs, audit log e métricas possuem correlação sem payload integral ou credenciais;
- [ ] testes unitários passam sem rede e sem credencial real;
- [ ] testes de integração PostgreSQL passam;
- [ ] migration de deduplicação de updates aplica em banco vazio e sobre a Sprint 7;
- [ ] updates, conversas, tool results e lembretes persistem após reinicialização;
- [ ] documentação atualizada com webhook, HTTPS, configuração e limites seguros;
- [ ] `.venv` recriável a partir dos arquivos versionados, sem instalação global;
- [ ] código sem comentários desnecessários;
- [ ] Docker, `GET /health`, OpenAPI, `POST /api/v1/chat` e `POST /webhooks/telegram` validados;
- [ ] nenhuma funcionalidade fora do escopo foi implementada como atalho.
