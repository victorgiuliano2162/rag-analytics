# Etapa 01: Ambiente e fundações

**Objetivo:** ter o esqueleto do projeto rodando, com banco, Ollama (para embeddings `bge-m3`) e verificações de qualidade de código funcionando, antes de escrever qualquer lógica de RAG.

**Duração estimada:** 1 sessão.

## Pré-requisitos

| Item | Para quê | Verificação |
|---|---|---|
| Docker + Compose | Postgres com pgvector e unaccent | `docker compose version` |
| Ollama | Embeddings locais (`bge-m3`) e fallback LLM opcional | `ollama --version` |
| pandoc | Conversão docx para markdown + extração de imagens | `pandoc --version` |
| uv | Python e dependências | `uv --version` |
| Git | Versionamento | `git --version` |
| Node 20+ | Só na etapa 08 | `node --version` |

## Passos

### 1. Registrar a máquina

- [ ] Criar `docs/maquina.md` com: modelo do processador, número de núcleos/threads, RAM total, sistema operacional, versão do Ollama.
- [ ] Útil para registrar tempos de indexação (`bge-m3`) e eventuais testes do fallback local.

### 2. Criar o repositório

- [ ] `git init` e `.gitignore` incluindo `.env`, `build/`, `.venv/`, `web/node_modules/`, `eval/results/`.
- [ ] Estrutura de pastas (já preparada para múltiplos projetos, autenticação e analytics):

```
rag-analytics/
├── docker-compose.yml
├── pyproject.toml
├── .env.example
├── corpus/                          # documentos de origem separados por projeto
│   └── <project-slug>/              # ex.: projeto-principal/
│       ├── manifest.yaml
│       ├── docx/
│       ├── md/
│       ├── mermaid/
│       └── pdf/
├── build/                           # derivados (markdown convertido e imagens); fora do git
├── docs/
│   ├── maquina.md
│   └── decisoes/                    # ADRs
├── eval/
│   ├── <project-slug>/
│   │   └── questions.yaml
│   └── results/
├── migrations/
│   ├── 001_init.sql                 # projetos, documentos, chunks, unaccent/tsv (etapa 02)
│   ├── 002_auth_and_secrets.sql     # usuários, sessões, vínculos, segredos, auditoria (etapa 06b)
│   └── 003_analytics.sql            # query_logs e índices de analytics (etapas 07 e 08b)
├── src/rag/
│   ├── settings.py
│   ├── cli.py
│   ├── store.py
│   ├── embeddings.py
│   ├── ingest/                      # convert.py, chunk.py, mermaid.py, pipeline.py
│   ├── llm/                         # base.py, gemini.py, ollama.py, factory.py
│   ├── auth/                        # passwords.py, sessions.py, rbac.py, secrets.py (etapa 06b)
│   ├── analytics/                   # keywords.py, clustering.py, queries.py (etapa 08b)
│   ├── prompt.py
│   ├── answer.py
│   ├── api.py
│   └── diagnostics/                 # corpus.py, retrieval.py, llm_bench.py
├── tests/
└── web/                             # Vue (etapas 08 e 08b)
```

### 3. Projeto Python

- [ ] `uv init --package` e fixar Python 3.12 ou superior.
- [ ] Dependências de execução: `fastapi`, `uvicorn[standard]`, `psycopg[binary,pool]`, `pgvector`, `httpx`, `pydantic`, `pydantic-settings`, `pyyaml`, `typer`, `rich`, `markdown-it-py`, `pwdlib[bcrypt]`, `cryptography`.
- [ ] Dependências de desenvolvimento: `pyright`, `ruff`, `pytest`, `pytest-asyncio`.
- [ ] Expor o comando `rag` em `[project.scripts]` apontando para `rag.cli:app` (Typer).
- [ ] Configurar rigor de tipos e estilo no `pyproject.toml`:

```toml
[tool.pyright]
typeCheckingMode = "strict"
include = ["src", "tests"]

[tool.ruff]
line-length = 100

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B", "ANN"]
```

### 4. Banco de dados

- [ ] `docker-compose.yml`:

```yaml
services:
  db:
    image: pgvector/pgvector:pg17
    environment:
      POSTGRES_USER: rag
      POSTGRES_PASSWORD: rag
      POSTGRES_DB: rag
    ports: ["127.0.0.1:5432:5432"]
    volumes: ["pgdata:/var/lib/postgresql/data"]
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U rag"]
      interval: 5s
      retries: 10
volumes:
  pgdata:
```

- [ ] `docker compose up -d` e confirmar que o serviço fica `healthy`.
- [ ] Publicar a porta só em `127.0.0.1`, para o banco não ficar exposto na rede.

### 5. Ollama (embeddings locais)

- [ ] Instalar o Ollama no próprio sistema (não em contêiner, para simplificar o acesso à CPU/RAM).
- [ ] `ollama pull bge-m3` (embeddings). Rodar embeddings localmente é rápido mesmo em CPU e evita consumir a cota do free tier do Gemini na indexação e nas consultas.
- [ ] Não é necessário baixar LLMs locais agora (a geração padrão usará Gemini free tier na etapa 06; LLMs no Ollama ficam opcionais para contingência offline).

### 6. Configuração

- [ ] `settings.py` com `pydantic-settings` lendo `.env` (variáveis listadas em `00-visao-geral.md`, com `LLM_PROVIDER=gemini` como padrão).
- [ ] Gerar `APP_SECRET_KEY` para o `.env` local (ex.: `uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`).
- [ ] `.env.example` versionado (com placeholders), `.env` nunca versionado.

### 7. Comando `rag doctor`

- [ ] Verificar conexão com o Postgres e a existência das extensões `vector` e `unaccent` (criadas na migração 001).
- [ ] Verificar se o Ollama responde (`GET /api/tags`) e se `bge-m3` está listado.
- [ ] Gerar o embedding de uma frase de teste e confirmar que o vetor tem **1024** dimensões.
- [ ] Validar se `APP_SECRET_KEY` tem formato Fernet válido (aviso claro se estiver ausente).
- [ ] Se `GEMINI_API_KEY` estiver definida, apenas registrar “configurada via `.env`” (a chamada real e a leitura do banco ficam para as etapas 06 e 06b).
- [ ] Saída em tabela (Rich) com ✔/✘ por item e código de saída diferente de zero em caso de falha.

### 8. Verificações de qualidade

- [ ] `uv run ruff check .`, `uv run ruff format --check .` e `uv run pyright` passam no esqueleto.
- [ ] Um teste trivial em `tests/` roda com `uv run pytest`.
- [ ] (Opcional) `Makefile` ou `justfile` com `check`, `test`, `doctor`.

## Entregáveis

- Repositório com a estrutura acima, `docker-compose.yml`, `pyproject.toml`, `.env.example`.
- `docs/maquina.md` preenchido.
- Comando `rag doctor`.

## Marco M0

`uv run rag doctor` termina com todos os itens verdes, e `ruff` e `pyright` passam sem erros.

## Armadilhas

- **Porta 5432 ocupada** por outro Postgres local: mude a porta publicada no compose e a `DATABASE_URL`.
- **Ollama em contêiner** costuma complicar a rede e o uso de recursos. Instalado no sistema, a API fica em `127.0.0.1:11434`.
- **Dimensão do vetor:** se trocar de modelo de embeddings mais tarde, a coluna `vector(1024)` e todos os vetores precisam ser refeitos.
- **Perder `APP_SECRET_KEY`:** se a chave mestra for trocada sem re-criptografar `app_secrets`, a chave do Gemini salva no banco não poderá ser lida e precisará ser cadastrada novamente.

## Próxima etapa

`02-ingestao-e-indexacao.md`
