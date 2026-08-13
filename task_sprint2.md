# Sprint 2 — LLM e conversação

## Objetivo

Implementar a primeira conversa funcional do Assistente Virtual Pessoal por meio do Assistant Core e de uma interface abstrata de LLM, utilizando o Gemini como provider inicial sem acoplar as regras da aplicação ao SDK ou ao modelo do fornecedor.

## Decisão técnica da sprint

O provider inicial desta sprint será o Gemini. A integração deverá utilizar o SDK Python oficial `google-genai`, encapsulado por `GeminiProvider` atrás do contrato `LLMProvider`.

Essa decisão substitui, para a implementação inicial, a sugestão de Groq presente no plano macro da SPEC, mas preserva integralmente o princípio P-004: trocar o provider não poderá exigir alterações no Assistant Core, na API, na persistência de conversas ou nas futuras tools.

O modelo Gemini deverá ser configurado por `LLM_MODEL`. Nenhum identificador de modelo deverá ser fixado nas regras de negócio.

## Diretriz de código

O código não deverá conter comentários desnecessários. Comentários somente poderão ser utilizados quando explicarem uma decisão, restrição ou comportamento que não possa ser compreendido claramente pela própria estrutura e nomenclatura do código.

## Entrega esperada

```text
POST /api/v1/chat
        ↓
AssistantService
        ↓
LLMProvider
        ↓
GeminiProvider
        ↓
resposta em português persistida na conversa
```

## Escopo da sprint

- Contrato abstrato e tipos comuns para providers de LLM;
- integração com a API do Gemini por meio do SDK oficial;
- seleção do provider por configuração;
- prompt de sistema e montagem controlada de contexto;
- modelos, migration e repositórios de conversas e mensagens;
- Assistant Core para conversas sem tools;
- endpoint interno `POST /api/v1/chat`;
- tratamento de erros, timeouts e respostas inválidas do provider;
- metadados básicos de observabilidade da chamada à LLM;
- testes unitários, testes de integração e documentação;
- execução local no `.venv` e em Docker.

## Fora do escopo

- Tool Registry, Tool Executor, execução de tools e audit log de tool calls;
- function calling automático do SDK do Gemini;
- agenda, lembretes, contas e finanças;
- interpretação e persistência de datas de domínio;
- integração com Telegram e autenticação do usuário do Telegram;
- streaming de respostas;
- anexos, imagens, áudio, vídeo e geração multimodal;
- pesquisa web, grounding, code execution e tools nativas do Gemini;
- memória semântica, RAG ou envio de todo o histórico ao modelo;
- providers Groq, OpenAI, Ollama ou outros adapters alternativos.

---

## Tarefas

### S2-001 — Configurar dependências e variáveis do Gemini

**Descrição:** preparar o projeto para utilizar o Gemini no desenvolvimento local e nos containers, mantendo credenciais e escolha de modelo fora do código.

**Atividades:**

- [x] Adicionar o SDK oficial `google-genai` às dependências de produção no `pyproject.toml`;
- [x] instalar a dependência no `.venv` com `python -m pip install -e ".[dev]"`;
- [x] definir `LLM_PROVIDER=gemini` como configuração suportada nesta sprint;
- [x] validar `LLM_MODEL` e `LLM_API_KEY` como obrigatórios quando o provider ativo for `gemini`;
- [x] manter `LLM_MODEL` configurável, sem fixar o modelo nas regras de negócio;
- [x] atualizar o `.env.example` com valores fictícios ou vazios para as configurações da LLM;
- [x] garantir que a chave da API não seja versionada, exibida em erros ou registrada em logs;
- [x] garantir que a dependência seja instalada durante o build da imagem Docker sem copiar o `.venv` local.

**Critérios de aceite:**

- Um `.venv` novo instala todas as dependências somente a partir dos arquivos versionados;
- a aplicação inicia com configuração válida do Gemini;
- configuração ausente ou inválida falha com mensagem clara e sem revelar segredos;
- trocar `LLM_MODEL` exige somente alterar uma variável de ambiente;
- nenhuma chave real está presente no repositório ou na imagem Docker.

**Dependências:** Sprint 1 concluída.

---

### S2-002 — Definir o contrato abstrato de LLM

**Descrição:** criar uma interface independente de fornecedor para que o Assistant Core não conheça os tipos do SDK do Gemini.

**Atividades:**

- [x] Criar `app/llm/base.py` com o contrato abstrato `LLMProvider`;
- [x] definir uma operação assíncrona `generate(...)` para geração de resposta;
- [x] criar tipos internos e validados para mensagens de entrada, papéis, requisição e resposta;
- [x] representar no retorno ao menos texto, provider, modelo, identificador da requisição quando disponível e métricas de uso quando disponíveis;
- [x] definir exceções próprias para configuração, autenticação, limite de uso, timeout, indisponibilidade e resposta inválida;
- [x] impedir que tipos específicos do SDK `google-genai` escapem do adapter;
- [x] manter o contrato extensível para o tool calling da Sprint 3 sem implementá-lo antecipadamente.

**Critérios de aceite:**

- `AssistantService` poderá depender apenas de `LLMProvider` e dos tipos internos;
- o contrato poderá ser implementado por um provider falso nos testes;
- nenhum módulo fora de `app/llm` precisará importar `google.genai`;
- entradas e respostas inválidas serão rejeitadas de forma controlada;
- testes unitários cobrem o contrato, os tipos e as exceções.

**Dependências:** S2-001.

---

### S2-003 — Implementar o GeminiProvider

**Descrição:** implementar o adapter responsável por traduzir o contrato interno para a API do Gemini e normalizar sua resposta.

**Atividades:**

- [x] Criar `app/llm/gemini.py` com `GeminiProvider` implementando `LLMProvider`;
- [x] inicializar o cliente com `LLM_API_KEY` e usar o modelo definido em `LLM_MODEL`;
- [x] utilizar a API assíncrona do SDK para não bloquear o servidor ASGI;
- [x] converter mensagens e instrução de sistema internas para o formato aceito pelo Gemini;
- [x] converter a resposta do Gemini para o tipo interno do projeto;
- [x] rejeitar resposta vazia, bloqueada ou sem conteúdo textual utilizável;
- [x] normalizar erros do SDK para as exceções definidas em `app/llm/base.py`;
- [x] aplicar timeout configurável à chamada externa;
- [x] liberar corretamente os recursos do cliente no encerramento da aplicação;
- [x] não habilitar function calling automático, tools nativas, grounding ou execução de código.

**Critérios de aceite:**

- Uma requisição válida produz uma resposta interna independente do SDK;
- timeout, autenticação inválida, rate limit, indisponibilidade e resposta vazia possuem tratamento controlado;
- o loop de eventos não é bloqueado pela chamada à LLM;
- a chave da API não aparece em logs, exceções propagadas ou respostas HTTP;
- testes unitários usam mocks e não consomem a API real.

**Dependências:** S2-002.

---

### S2-004 — Implementar seleção e ciclo de vida do provider

**Descrição:** centralizar a criação e a seleção do provider para preservar a independência exigida pela SPEC.

**Atividades:**

- [x] Criar o roteador ou fábrica de providers em `app/llm/router.py`;
- [x] selecionar `GeminiProvider` a partir de `LLM_PROVIDER=gemini`;
- [x] rejeitar providers não suportados com erro de configuração claro;
- [x] disponibilizar o provider ao Assistant Core por injeção de dependência;
- [x] criar uma única instância reutilizável do cliente por processo quando apropriado;
- [x] integrar a abertura e o fechamento do provider ao lifespan do FastAPI;
- [x] permitir a substituição por um provider falso nos testes sem alterar configuração global ou acessar a rede.

**Critérios de aceite:**

- O Assistant Core não instancia o Gemini diretamente;
- a seleção do provider está concentrada em um único módulo;
- recursos do cliente são encerrados no shutdown da aplicação;
- provider desconhecido impede uma inicialização inconsistente;
- testes comprovam a seleção, a injeção e o encerramento do provider.

**Dependências:** S2-003.

---

### S2-005 — Persistir conversas e mensagens

**Descrição:** implementar a fonte de verdade do histórico conversacional conforme a seção 19 da SPEC.

**Atividades:**

- [x] Criar os modelos SQLAlchemy necessários para `users`, `conversations` e `messages`;
- [x] definir relacionamentos, chaves, índices e restrições de integridade;
- [x] suportar os papéis `user`, `assistant`, `tool` e `system`, sem produzir mensagens de tool nesta sprint;
- [x] armazenar timestamps com timezone;
- [x] criar uma migration Alembic incremental para as novas tabelas;
- [x] garantir que o conteúdo das mensagens use tipo adequado a textos maiores;
- [x] definir uma estratégia determinística para o único usuário interno usado no endpoint de teste;
- [x] validar upgrade em banco vazio, upgrade sobre a Sprint 1 e downgrade da revisão.

**Critérios de aceite:**

- Conversas e mensagens permanecem disponíveis após reinicialização da API e dos containers;
- a ordem das mensagens pode ser reconstruída deterministicamente;
- papéis inválidos e referências inexistentes são rejeitados;
- datas persistidas possuem timezone definido;
- migrations podem ser aplicadas e revertidas sem edição manual.

**Dependências:** S2-001 e infraestrutura de banco da Sprint 1.

---

### S2-006 — Implementar repositórios de conversação

**Descrição:** encapsular o acesso ao banco para que o Assistant Core não execute consultas SQL nem manipule sessões diretamente.

**Atividades:**

- [x] Criar repositórios para usuário, conversa e mensagem;
- [x] implementar obtenção ou criação controlada do usuário interno;
- [x] implementar criação e consulta de conversa;
- [x] implementar persistência de mensagens do usuário e do assistente;
- [x] carregar somente as mensagens recentes dentro de um limite configurável;
- [x] ordenar mensagens de forma estável;
- [x] garantir commit, rollback e fechamento corretos das sessões;
- [x] diferenciar conversa inexistente de falha de persistência.

**Critérios de aceite:**

- O Assistant Core utiliza somente métodos de repositório para acessar conversas;
- o limite de contexto impede o carregamento irrestrito do histórico;
- falhas durante a persistência não deixam transações parciais confirmadas;
- testes de integração validam criação, recuperação, ordenação e persistência no PostgreSQL.

**Dependências:** S2-005.

---

### S2-007 — Criar o prompt de sistema e o construtor de contexto

**Descrição:** montar somente o contexto necessário para cada chamada à LLM, respeitando os princípios de segurança e fonte da verdade da SPEC.

**Atividades:**

- [x] Criar o prompt de sistema versionado em `app/assistant/prompts.py`;
- [x] instruir o assistente a responder em português do Brasil de forma clara e concisa;
- [x] incluir data e hora atuais e o timezone configurado;
- [x] incluir somente as mensagens recentes carregadas pelo repositório;
- [x] não enviar o banco, credenciais, configurações sensíveis ou dados históricos não solicitados;
- [x] informar que valores, saldos, compromissos, contas e lembretes não podem ser inventados;
- [x] orientar uma resposta segura quando a solicitação depender de tools ainda indisponíveis nesta sprint;
- [x] manter o prompt independente do Gemini e sem detalhes do SDK.

**Critérios de aceite:**

- O contexto contém somente system prompt, data/hora, timezone e histórico recente nesta sprint;
- o limite de mensagens é respeitado;
- nenhum segredo é incluído no conteúdo enviado ao provider;
- o prompt não afirma ter executado funcionalidades ainda inexistentes;
- testes unitários usam relógio controlado e verificam timezone e recorte de contexto.

**Dependências:** S2-002 e S2-006.

---

### S2-008 — Implementar o AssistantService para conversa sem tools

**Descrição:** orquestrar o recebimento da mensagem, a recuperação do contexto, a chamada ao provider e a persistência da resposta.

**Atividades:**

- [x] Criar `app/assistant/service.py` com `AssistantService`;
- [x] aceitar uma nova mensagem e um identificador opcional de conversa;
- [x] criar uma conversa quando nenhum identificador for informado;
- [x] validar que uma conversa informada pertence ao usuário interno autorizado;
- [x] persistir a mensagem do usuário antes de chamar a LLM;
- [x] carregar e montar o contexto limitado da conversa;
- [x] chamar exclusivamente o contrato `LLMProvider`;
- [x] persistir a resposta do assistente somente após receber conteúdo válido;
- [x] retornar identificador da conversa, texto da resposta e metadados não sensíveis;
- [x] preservar um estado consistente quando a LLM ou o banco falhar;
- [x] deixar explícito que tool calls não são executadas nesta sprint.

**Critérios de aceite:**

- Uma primeira mensagem cria a conversa e retorna seu identificador;
- mensagens seguintes podem continuar a mesma conversa;
- usuário e assistente são persistidos na ordem correta;
- uma falha do provider não gera uma mensagem fictícia do assistente;
- o serviço funciona com qualquer implementação válida de `LLMProvider`;
- testes unitários não acessam rede nem dependem do Gemini real.

**Dependências:** S2-004, S2-006 e S2-007.

---

### S2-009 — Implementar o endpoint interno de chat

**Descrição:** expor o fluxo conversacional para testes por meio da API definida na seção 20 da SPEC.

**Atividades:**

- [x] Criar `POST /api/v1/chat`;
- [x] definir schema de entrada com `message` obrigatório e `conversation_id` opcional;
- [x] rejeitar mensagens vazias ou acima do limite configurado;
- [x] definir schema de saída com `conversation_id` e `response`;
- [x] injetar o `AssistantService` sem instanciar dependências externas na rota;
- [x] mapear erros de entrada, conversa inexistente, provider indisponível, timeout e falha interna para respostas HTTP controladas;
- [x] não retornar stack trace, chave, prompt interno ou resposta bruta do SDK;
- [x] preservar `GET /health` e a documentação OpenAPI existentes.

**Critérios de aceite:**

- Uma mensagem válida retorna resposta da LLM e identificador de conversa;
- o contrato da rota aparece corretamente no OpenAPI;
- entradas inválidas retornam erro 4xx;
- indisponibilidade ou timeout do provider retornam erro transitório apropriado;
- respostas de erro não expõem dados sensíveis;
- testes cobrem primeira mensagem, continuação e principais falhas.

**Dependências:** S2-008.

---

### S2-010 — Implementar observabilidade e proteção da integração LLM

**Descrição:** registrar o comportamento operacional mínimo da chamada externa sem armazenar credenciais ou conteúdo conversacional desnecessário.

**Atividades:**

- [x] gerar ou propagar `request_id` por requisição de chat;
- [x] registrar timestamp, identificador interno do usuário, latência, provider, modelo e erro quando houver;
- [x] registrar métricas de uso de tokens quando fornecidas pelo provider;
- [x] não registrar API key, cabeçalhos de autenticação, prompt completo ou conteúdo integral das mensagens;
- [x] classificar falhas transitórias e permanentes;
- [x] limitar tentativas automáticas a operações seguras e evitar duplicação de mensagens persistidas;
- [x] manter mensagens públicas de erro genéricas e logs internos úteis para diagnóstico;
- [x] testar sanitização de erros que contenham acidentalmente valores sensíveis.

**Critérios de aceite:**

- Cada chamada pode ser correlacionada por `request_id`;
- logs contêm os campos mínimos aplicáveis do RNF-005;
- chaves e tokens nunca aparecem nos logs ou nas respostas HTTP;
- retries, se habilitados, são limitados e não duplicam efeitos persistentes;
- testes automatizados confirmam a sanitização e o mapeamento de falhas.

**Dependências:** S2-003, S2-008 e S2-009.

---

### S2-011 — Completar testes e documentação da Sprint 2

**Descrição:** consolidar a cobertura automatizada e documentar a configuração, execução e diagnóstico da conversa com Gemini.

**Atividades:**

- [x] Cobrir configuração, contrato, roteador, adapter, contexto, repositórios, serviço e endpoint com testes unitários;
- [x] usar provider falso ou mocks em toda a suíte padrão;
- [x] adicionar testes de integração com PostgreSQL para migrations e persistência da conversa;
- [x] adicionar um teste real do Gemini separado, opt-in e ignorado quando não houver credencial explícita;
- [x] garantir que a suíte padrão não dependa de internet, chave real, cota ou disponibilidade do Gemini;
- [x] atualizar o README com configuração de `LLM_PROVIDER`, `LLM_MODEL` e `LLM_API_KEY`;
- [x] documentar a criação e ativação do `.venv`, a reinstalação das dependências e os comandos de teste;
- [x] documentar exemplos de chamada e continuação de conversa em `POST /api/v1/chat`;
- [x] documentar execução em Docker, timeout, erros comuns e uso responsável da chave;
- [x] registrar claramente os itens fora do escopo da sprint.

**Critérios de aceite:**

- Testes unitários e de integração passam sem acessar a API real do Gemini;
- o teste real só executa mediante opção e credencial explícitas;
- uma pessoa consegue configurar e testar o chat seguindo apenas o README;
- comandos Python locais usam o `.venv` e `python -m`;
- documentação e exemplos não contêm chaves reais.

**Dependências:** S2-005, S2-009 e S2-010.

---

### S2-012 — Executar validação final da Sprint 2

**Descrição:** verificar a entrega completa em ambiente limpo, incluindo persistência, desacoplamento do provider e uma chamada controlada ao Gemini.

**Atividades:**

- [x] Recriar o `.venv` e instalar as dependências somente a partir dos arquivos versionados;
- [x] executar lint e toda a suíte padrão sem acesso à API do Gemini;
- [x] aplicar as migrations em um PostgreSQL vazio;
- [x] construir as imagens Docker sem cache;
- [x] iniciar o ambiente com Docker Compose e confirmar API e banco saudáveis;
- [x] validar o OpenAPI e `POST /api/v1/chat` com provider controlado no ambiente de teste;
- [ ] executar, mediante credencial disponibilizada exclusivamente pelo ambiente, uma chamada real ao Gemini;
- [x] continuar a mesma conversa e confirmar o uso do histórico recente;
- [x] reiniciar os containers e confirmar a persistência das conversas e mensagens;
- [x] simular timeout, rate limit, resposta vazia e indisponibilidade do provider;
- [x] inspecionar logs e respostas para confirmar que não há credenciais ou conteúdo sensível indevido;
- [x] confirmar que nenhum módulo fora de `app/llm` importa tipos do SDK do Gemini;
- [x] revisar todos os itens aplicáveis da Definition of Done.

**Critérios de aceite:**

- `POST /api/v1/chat` retorna uma resposta real do Gemini com configuração válida;
- a suíte padrão é determinística e passa sem rede ou credencial real;
- conversas permanecem disponíveis após reinicialização;
- falhas externas produzem respostas controladas e não corrompem o histórico;
- o Assistant Core permanece independente do Gemini;
- não existem erros bloqueadores conhecidos nem funcionalidades fora do escopo implementadas como atalho.

**Dependências:** S2-011.

---

## Ordem sugerida de execução

```text
S2-001 → S2-002 → S2-003 → S2-004 ───────────────┐
    └────────────→ S2-005 → S2-006 → S2-007 ─────┤
                                                   ↓
                                                S2-008
                                                   ↓
                                                S2-009
                                                   ↓
                                                S2-010
                                                   ↓
                                                S2-011
                                                   ↓
                                                S2-012
```

## Definition of Done da sprint

- [x] Implementação concluída e revisada;
- [x] entradas, configurações e respostas do provider validadas;
- [x] erros do Gemini tratados sem exposição de dados sensíveis;
- [x] testes unitários passando sem rede e sem credencial real;
- [x] testes de integração com PostgreSQL passando;
- [ ] teste real opt-in do Gemini validado com credencial fornecida pelo ambiente;
- [x] migrations aplicáveis em banco vazio e sobre a revisão da Sprint 1;
- [x] conversas e mensagens persistidas após reinicialização;
- [x] contexto limitado às mensagens recentes e às informações permitidas pela SPEC;
- [x] Assistant Core e API sem dependência direta do SDK do Gemini;
- [x] troca de modelo possível somente por configuração;
- [x] logs com correlação e metadados operacionais, sem chaves ou conteúdo sensível indevido;
- [x] documentação atualizada;
- [x] ambiente `.venv` recriável a partir do `pyproject.toml`;
- [x] nenhuma dependência Python de desenvolvimento exige instalação global;
- [x] `.venv/` ignorado pelo Git e pelo Docker;
- [x] código sem comentários desnecessários;
- [x] execução validada em Docker;
- [x] `GET /health` continua respondendo conforme a Sprint 1;
- [x] `POST /api/v1/chat` responde conforme o contrato da Sprint 2;
- [x] nenhuma tool, operação financeira, agenda, lembrete ou integração Telegram foi implementada nesta sprint.

## Critério de conclusão

A Sprint 2 estará concluída quando, com API e PostgreSQL executando em Docker, for possível enviar:

```http
POST /api/v1/chat
Content-Type: application/json
```

```json
{
  "message": "Olá, quem é você?"
}
```

e receber uma resposta em português gerada pelo Gemini, acompanhada de um identificador de conversa que permita continuar o diálogo sem perder o histórico após a reinicialização dos containers.

O mesmo fluxo deverá permanecer testável com um provider falso, demonstrando que o Assistant Core, a API e a persistência não dependem diretamente do Gemini.

## Referências técnicas

- [Google Gen AI SDK para Python](https://googleapis.github.io/python-genai/);
- [Documentação da Gemini API](https://ai.google.dev/gemini-api/docs).
