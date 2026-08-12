# Assistente Virtual Pessoal

## Estado atual

Este repositório contém a fundação técnica da Sprint 1: FastAPI, PostgreSQL,
SQLAlchemy, Alembic, health check, testes e arquivos de Docker. Os módulos de
conversa, LLM, agenda, lembretes, contas e finanças ainda não foram implementados.

O ponto de entrada da API é `app.main:app`.

## Pré-requisitos

- Python 3.12 ou superior para desenvolvimento local;
- Docker Engine ou Docker Desktop com Docker Compose para executar a stack;
- acesso à rede apenas na primeira instalação das dependências Python ou build
  da imagem Docker.

## Configuração

Crie o arquivo local de configuração a partir do exemplo:

```powershell
Copy-Item .env.example .env
```

No Linux ou macOS:

```bash
cp .env.example .env
```

O arquivo `.env` não é versionado. Os valores em `.env.example` são somente
exemplos de desenvolvimento; substitua `POSTGRES_PASSWORD` antes de utilizar
qualquer ambiente que não seja local.

No Docker Compose, a API usa automaticamente o host `db` para alcançar o
PostgreSQL. O banco não publica porta no host. Para executar a API diretamente
fora do Docker, defina `DATABASE_URL` para um PostgreSQL acessível a partir da
máquina local.

## Desenvolvimento local

Todas as dependências Python devem ficar no ambiente virtual `.venv`; não
instale pacotes globalmente.

Crie e ative o ambiente no Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

No Linux ou macOS:

```bash
python -m venv .venv
source .venv/bin/activate
```

Com o ambiente ativado, instale o projeto e as dependências de desenvolvimento:

```bash
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

Para iniciar a API fora do Docker, configure uma `DATABASE_URL` válida e use:

```bash
python -m uvicorn app.main:app --reload
```

## Executar com Docker Compose

Com Docker disponível, inicie a stack completa:

```bash
docker compose up --build
```

Para executar em segundo plano:

```bash
docker compose up -d --build
```

O Compose inicia os serviços nesta ordem:

```text
PostgreSQL saudável → migrations aplicadas → API disponível
```

Verifique o estado dos serviços:

```bash
docker compose ps
```

A API fica disponível em `http://localhost:8000`.

```powershell
Invoke-RestMethod http://localhost:8000/health
```

No Linux ou macOS:

```bash
curl http://localhost:8000/health
```

Com banco disponível, a resposta esperada é:

```json
{
  "status": "ok"
}
```

A documentação interativa está em `http://localhost:8000/docs` e o contrato
OpenAPI em `http://localhost:8000/openapi.json`.

Para acompanhar logs:

```bash
docker compose logs -f api
docker compose logs -f migrate
docker compose logs -f db
```

Para encerrar os containers sem remover os dados persistidos:

```bash
docker compose down
```

Os dados do PostgreSQL ficam no volume nomeado `postgres_data` e sobrevivem a
reinicializações normais dos containers.

## Migrations

O serviço `migrate` aplica `alembic upgrade head` antes de a API iniciar.

Para criar uma migration durante o desenvolvimento local, com uma
`DATABASE_URL` válida:

```bash
python -m alembic revision --autogenerate -m "descricao_da_migration"
```

Para aplicar, consultar ou reverter migrations:

```bash
python -m alembic upgrade head
python -m alembic current
python -m alembic downgrade -1
```

Com a stack já em execução, execute novamente as migrations pelo container:

```bash
docker compose run --rm migrate
```

## Testes e qualidade

Execute todos os testes:

```bash
python -m pytest
```

Execute somente os testes unitários:

```bash
python -m pytest tests/unit
```

Os testes de integração exigem um PostgreSQL de testes dedicado em
`TEST_DATABASE_URL`:

```powershell
$env:TEST_DATABASE_URL = "postgresql+psycopg://usuario:senha@host:5432/banco_de_testes"
python -m pytest tests/integration
```

Com Docker, crie uma stack isolada de testes que publica somente o banco de
testes na porta `55432`:

```powershell
docker compose -p assistente_virtual_test -f docker-compose.yml -f docker-compose.test.yml up -d --build
$env:TEST_DATABASE_URL = "postgresql+psycopg://app:change-me@localhost:55432/assistente_virtual"
python -m pytest tests/integration
docker compose -p assistente_virtual_test -f docker-compose.yml -f docker-compose.test.yml down
```

Execute as verificações estáticas:

```bash
python -m ruff check .
python -m ruff format --check .
```

## Problemas comuns

| Problema | Verificação |
| --- | --- |
| Docker não inicia | Confirme que Docker Desktop ou Docker Engine está em execução com `docker version`. |
| API não inicia | Verifique se `DATABASE_URL` está definida e se o valor tem formato PostgreSQL válido. |
| API não fica saudável | Consulte `docker compose logs db`, depois `docker compose logs migrate` e `docker compose logs api`. |
| Falha ao conectar ao banco fora do Docker | O host `db` só existe dentro da rede Compose; use um host acessível localmente. |
| Migrations não aplicam | Confirme que o banco está saudável e execute `docker compose run --rm migrate`. |
| Integrações são ignoradas | Defina `TEST_DATABASE_URL` apontando para um PostgreSQL de testes isolado. |
| Erro de módulo Python | Ative `.venv` e reinstale com `python -m pip install -e ".[dev]"`. |

## Segurança e limites atuais

- O PostgreSQL não expõe porta pública por padrão;
- `.env`, `.venv` e credenciais não entram no Git ou na imagem Docker;
- a imagem da API usa um usuário sem privilégios de root;
- o health check não expõe detalhes de conexão;
- Telegram, LLM, agenda, lembretes, contas e finanças permanecem fora do escopo
  desta Sprint 1.
