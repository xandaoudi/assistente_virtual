# Sprint 1 — Foundation

## Objetivo

Preparar a fundação técnica do Assistente Virtual Pessoal para que o desenvolvimento Python seja isolado em um ambiente virtual `.venv` e a API e o PostgreSQL possam ser iniciados de forma reproduzível com Docker Compose, com configuração por variáveis de ambiente, versionamento do banco via Alembic e um endpoint de health check.

## Entrega esperada

```text
docker compose up --build
        ↓
API FastAPI + PostgreSQL funcionando
        ↓
GET /health retorna HTTP 200
```

## Escopo da sprint

- Estrutura inicial do repositório;
- projeto Python 3.12+, ambiente virtual `.venv` e gerenciamento de dependências;
- aplicação FastAPI;
- configuração centralizada por variáveis de ambiente;
- PostgreSQL;
- SQLAlchemy e gerenciamento de sessão/conexão;
- Alembic;
- Dockerfile e Docker Compose;
- health check da API e verificação da conexão com o banco;
- testes e documentação da fundação.

## Fora do escopo

- Integração com LLM ou Telegram;
- Assistant Core e conversações;
- tool calling;
- modelos e regras de negócio de agenda, lembretes, contas e finanças;
- autenticação, rate limiting, backup e observabilidade completa.

---

## Tarefas

### S1-001 — Estruturar o projeto ✅

**Descrição:** criar a estrutura mínima da aplicação conforme a SPEC, deixando os diretórios das funcionalidades futuras preparados sem implementar regras de negócio.

**Atividades:**

- [x] Criar o pacote `app` e o ponto de entrada `app/main.py`;
- [x] criar os diretórios `app/assistant`, `app/llm`, `app/tools`, `app/models`, `app/schemas`, `app/repositories`, `app/services`, `app/telegram` e `app/workers`;
- [x] criar os diretórios `migrations`, `tests/unit`, `tests/integration` e `tests/e2e`;
- [x] adicionar os arquivos `__init__.py` necessários;
- [x] manter módulos ainda não implementados sem comportamento fictício.

**Critérios de aceite:**

- A estrutura básica segue a seção 25 da SPEC;
- o pacote `app` pode ser importado sem erros;
- a aplicação possui um único ponto de entrada documentado.

**Dependências:** nenhuma.

---

### S1-002 — Configurar o projeto Python e as dependências ✅

**Descrição:** definir o projeto para Python 3.12+, criar um ambiente virtual local `.venv` e declarar as dependências necessárias para a fundação e os testes.

**Atividades:**

- [x] Criar `pyproject.toml` com metadados e requisito de Python 3.12+;
- [x] criar o ambiente virtual local com `python -m venv .venv`;
- [x] documentar a ativação do `.venv` no Windows PowerShell e no Linux/macOS;
- [x] declarar as dependências exclusivas de desenvolvimento no extra `dev` do `pyproject.toml`;
- [x] instalar no `.venv` todas as dependências de produção e desenvolvimento com `python -m pip install -e ".[dev]"`;
- [x] adicionar FastAPI e servidor ASGI;
- [x] adicionar Pydantic Settings;
- [x] adicionar SQLAlchemy, Alembic e driver PostgreSQL;
- [x] adicionar dependências de teste e qualidade de código;
- [x] configurar o executor de testes;
- [x] adicionar `.venv/` ao `.gitignore`;
- [x] definir comandos padronizados para instalar, executar, testar e validar o projeto com o ambiente virtual ativado;
- [x] garantir que o ambiente possa ser removido e recriado somente com os arquivos versionados do projeto.

**Critérios de aceite:**

- As dependências podem ser instaladas em um `.venv` novo a partir dos arquivos versionados do projeto;
- a versão mínima do Python está declarada;
- `python`, `pip` e os executáveis do projeto resolvem para o `.venv` quando ele está ativado;
- o comando de instalação usa `python -m pip`, vinculando o instalador ao interpretador ativo;
- nenhuma dependência de desenvolvimento exige instalação global;
- `.venv/` está ignorado pelo Git;
- testes podem ser executados no ambiente virtual por um comando documentado;
- dependências de produção e desenvolvimento estão claramente identificadas.

**Dependências:** S1-001.

---

### S1-003 — Implementar a configuração da aplicação ✅

**Descrição:** centralizar configurações em `app/config.py`, carregadas de variáveis de ambiente e validadas na inicialização.

**Atividades:**

- [x] Implementar configurações tipadas para `APP_ENV`, `TIMEZONE`, `DATABASE_URL` e `LOG_LEVEL`;
- [x] aceitar as variáveis futuras `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USER_ID`, `LLM_PROVIDER`, `LLM_MODEL` e `LLM_API_KEY` sem torná-las obrigatórias nesta sprint;
- [x] usar `America/Sao_Paulo` como timezone padrão;
- [x] criar `.env.example` somente com valores de exemplo ou vazios;
- [x] garantir que `.env` e credenciais estejam ignorados pelo Git;
- [x] falhar com mensagem clara quando uma configuração obrigatória for inválida ou ausente.

**Critérios de aceite:**

- Configurações são lidas do ambiente sem valores sensíveis no código;
- a aplicação utiliza `America/Sao_Paulo` por padrão;
- nenhum token, senha, segredo ou chave real está versionado;
- testes cobrem valores padrão, sobrescrita pelo ambiente e configuração inválida.

**Dependências:** S1-002.

---

### S1-004 — Criar a aplicação FastAPI ✅

**Descrição:** implementar a fábrica ou instância principal da aplicação FastAPI e seu ciclo de vida básico.

**Atividades:**

- [x] Criar a aplicação em `app/main.py`;
- [x] definir nome e versão da API;
- [x] configurar o ciclo de inicialização e encerramento;
- [x] registrar as rotas da aplicação;
- [x] evitar inicializações com efeitos colaterais durante a importação dos módulos.

**Critérios de aceite:**

- A aplicação inicia com um servidor ASGI;
- a documentação OpenAPI é gerada sem erros;
- importar `app.main` não abre conexões permanentes nem inicia workers;
- a inicialização e o encerramento liberam recursos corretamente.

**Dependências:** S1-003.

---

### S1-005 — Configurar SQLAlchemy e a conexão com PostgreSQL ✅

**Descrição:** criar a infraestrutura de persistência que será reutilizada pelos módulos das próximas sprints.

**Atividades:**

- [x] Criar engine e fábrica de sessões do SQLAlchemy;
- [x] definir a base declarativa dos futuros modelos;
- [x] disponibilizar sessão por injeção de dependência;
- [x] garantir fechamento e rollback de sessões em caso de erro;
- [x] implementar uma verificação simples de conectividade com o banco;
- [x] configurar pool e timeouts com valores apropriados ao ambiente inicial.

**Critérios de aceite:**

- A API conecta ao PostgreSQL usando exclusivamente `DATABASE_URL`;
- sessões são encerradas após o uso;
- falhas de conexão geram erro controlado e não expõem credenciais;
- um teste de integração confirma a execução de uma consulta simples no PostgreSQL.

**Dependências:** S1-003.

---

### S1-006 — Configurar o Alembic ✅

**Descrição:** habilitar o versionamento do schema do banco antes da criação dos modelos de domínio.

**Atividades:**

- [x] Criar `alembic.ini` e inicializar o ambiente em `migrations`;
- [x] fazer o Alembic reutilizar `DATABASE_URL` da configuração;
- [x] conectar o metadata da base declarativa ao Alembic;
- [x] criar uma revisão inicial identificando a fundação do banco;
- [x] documentar os comandos para criar, aplicar e reverter uma migration.

**Critérios de aceite:**

- `alembic upgrade head` funciona em um banco vazio;
- executar `alembic upgrade head` novamente é seguro e não cria alterações;
- `alembic current` identifica a revisão aplicada;
- credenciais do banco não ficam gravadas no `alembic.ini`.

**Dependências:** S1-005.

---

### S1-007 — Implementar o endpoint de health check ✅

**Descrição:** disponibilizar um endpoint para verificar a disponibilidade da API e sua dependência de banco de dados.

**Atividades:**

- [x] Implementar `GET /health`;
- [x] retornar HTTP 200 e `{"status": "ok"}` quando a aplicação e o banco estiverem disponíveis;
- [x] executar uma consulta leve para validar a conexão com o PostgreSQL;
- [x] retornar status HTTP não saudável quando o banco estiver indisponível;
- [x] não incluir detalhes de conexão, stack traces ou segredos na resposta.

**Critérios de aceite:**

- Com o PostgreSQL disponível, `GET /health` retorna HTTP 200 e o contrato definido na SPEC;
- com o PostgreSQL indisponível, o endpoint não reporta um falso estado saudável;
- o endpoint possui testes unitários e de integração;
- a resposta não expõe informações sensíveis.

**Dependências:** S1-004 e S1-005.

---

### S1-008 — Containerizar a API ✅

**Descrição:** criar uma imagem reproduzível da aplicação para execução em Linux.

**Atividades:**

- [x] Criar `Dockerfile` baseado em Python 3.12+;
- [x] instalar somente as dependências necessárias à execução;
- [x] executar a aplicação com usuário sem privilégios de root;
- [x] configurar diretório de trabalho, comando de inicialização e porta da API;
- [x] criar `.dockerignore` para excluir Git, caches, ambiente virtual, testes e segredos;
- [x] adicionar health check da API à imagem ou ao serviço Compose.

**Critérios de aceite:**

- A imagem é construída sem depender de arquivos externos não documentados;
- o container inicia a API corretamente;
- o processo da aplicação não executa como root;
- arquivos `.env`, `.venv`, caches e segredos não são copiados para a imagem;
- a imagem instala suas próprias dependências e não reutiliza o ambiente virtual local.

**Dependências:** S1-002 e S1-004.

---

### S1-009 — Orquestrar API e PostgreSQL com Docker Compose ✅

**Descrição:** criar o ambiente local completo da Sprint 1.

**Atividades:**

- [x] Criar `docker-compose.yml` com os serviços da API e do PostgreSQL;
- [x] configurar health check para ambos os serviços;
- [x] fazer a API aguardar o banco ficar saudável;
- [x] persistir os dados do PostgreSQL em volume nomeado;
- [x] manter a porta do PostgreSQL sem publicação externa por padrão;
- [x] fornecer as configurações por variáveis de ambiente;
- [x] definir política de reinício adequada;
- [x] aplicar migrations de forma controlada antes de disponibilizar a API.

**Critérios de aceite:**

- `docker compose up --build` inicia API e banco;
- os dois serviços atingem estado saudável;
- reiniciar os containers não apaga os dados do PostgreSQL;
- o PostgreSQL não possui porta publicada no host por padrão;
- migrations são aplicadas sem intervenção manual no primeiro uso;
- `GET /health` responde com HTTP 200 pelo host.

**Dependências:** S1-006, S1-007 e S1-008.

---

### S1-010 — Adicionar testes automatizados da fundação ✅

**Descrição:** validar os principais contratos e reduzir regressões na infraestrutura criada.

**Atividades:**

- [x] Testar carregamento e validação das configurações;
- [x] testar a criação da aplicação FastAPI;
- [x] testar `GET /health` com banco disponível;
- [x] testar o comportamento do health check com falha no banco;
- [x] testar abertura, rollback e fechamento da sessão;
- [x] testar migrations em um PostgreSQL limpo;
- [x] separar claramente testes unitários e de integração.

**Critérios de aceite:**

- A suíte possui testes unitários e de integração relevantes para a sprint;
- os testes passam no `.venv` local e dentro de container;
- testes não dependem de credenciais reais;
- dados de teste são isolados e reproduzíveis.

**Dependências:** S1-003, S1-005, S1-006 e S1-007.

---

### S1-011 — Documentar execução e operação local ✅

**Descrição:** atualizar o `README.md` com as instruções mínimas para uma pessoa iniciar e validar a fundação do projeto.

**Atividades:**

- [x] Documentar pré-requisitos;
- [x] documentar a criação do ambiente com `python -m venv .venv`;
- [x] documentar a ativação do `.venv` no Windows PowerShell e no Linux/macOS;
- [x] documentar que instalações e comandos Python locais devem ocorrer com o `.venv` ativado;
- [x] documentar a instalação das dependências a partir do `pyproject.toml`;
- [x] documentar a criação do `.env` a partir do `.env.example`;
- [x] documentar build, inicialização, encerramento e consulta de logs;
- [x] documentar a URL do health check e da documentação OpenAPI;
- [x] documentar os comandos de Alembic;
- [x] documentar como executar testes unitários e de integração;
- [x] registrar problemas comuns de conexão com o PostgreSQL.

**Critérios de aceite:**

- Uma pessoa com Python 3.12+ consegue criar o `.venv`, instalar as dependências e executar os testes seguindo apenas o README;
- uma pessoa com Docker instalado consegue iniciar os containers seguindo apenas o README;
- todos os comandos documentados foram validados;
- a documentação não contém credenciais reais;
- limitações e itens fora do escopo da sprint estão explícitos.

**Dependências:** S1-009 e S1-010.

---

### S1-012 — Executar validação final da Sprint 1 ✅

**Descrição:** realizar a verificação integrada da entrega em um ambiente limpo.

**Atividades:**

- [x] Remover qualquer `.venv` anterior, criar um novo e instalar nele as dependências usando somente os arquivos versionados;
- [x] executar as validações Python locais com o novo `.venv` ativado;
- [x] Construir as imagens sem utilizar cache local;
- [x] iniciar o ambiente com Docker Compose;
- [x] confirmar o estado saudável da API e do PostgreSQL;
- [x] validar `GET /health` e a documentação OpenAPI;
- [x] confirmar a revisão atual do Alembic;
- [x] reiniciar os containers e confirmar a persistência do banco;
- [x] executar a suíte completa de testes;
- [x] inspecionar logs para confirmar que não há credenciais expostas.

**Critérios de aceite:**

- Todos os itens da Definition of Done aplicáveis à Sprint 1 foram atendidos;
- o fluxo de entrega da sprint funciona do início ao fim;
- não existem erros bloqueadores conhecidos;
- o resultado final corresponde a “API + banco funcionando”.

**Dependências:** S1-009, S1-010 e S1-011.

---

## Ordem sugerida de execução

```text
S1-001 → S1-002 → S1-003 ─┬→ S1-004 ───────────┐
                           └→ S1-005 → S1-006 ──┼→ S1-007
S1-002 → S1-008 ────────────────────────────────┘
S1-006 + S1-007 + S1-008 → S1-009
S1-003 + S1-005 + S1-006 + S1-007 → S1-010
S1-009 + S1-010 → S1-011 → S1-012
```

## Definition of Done da sprint

- [x] Implementação concluída e revisada;
- [x] entradas e configurações validadas;
- [x] erros tratados sem exposição de dados sensíveis;
- [x] testes unitários passando;
- [x] testes de integração com PostgreSQL passando;
- [x] migrations aplicáveis em um banco vazio;
- [x] documentação atualizada;
- [x] ambiente `.venv` recriável a partir do `pyproject.toml` e utilizado por todos os comandos Python locais;
- [x] nenhuma dependência Python de desenvolvimento instalada globalmente como requisito do projeto;
- [x] `.venv/` ignorado pelo Git e pelo Docker;
- [x] execução validada em Docker;
- [x] PostgreSQL sem porta pública por padrão;
- [x] dados preservados após reinicialização dos containers;
- [x] `GET /health` retorna HTTP 200 e `{"status": "ok"}`;
- [x] nenhuma funcionalidade fora do escopo foi implementada como solução provisória.

## Critério de conclusão

A Sprint 1 estará concluída quando, em um ambiente limpo, for possível executar:

```bash
docker compose up --build
```

e obter a API e o PostgreSQL em estado saudável, com migrations aplicadas, dados persistentes e o endpoint abaixo respondendo conforme a SPEC:

```http
GET /health
```

```json
{
  "status": "ok"
}
```
