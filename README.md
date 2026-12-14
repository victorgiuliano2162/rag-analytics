# RAG Analytics

Plataforma de perguntas e respostas sobre documentação de aplicações web (`.docx`, `.md`, `.mmd`/Mermaid) com **isolamento multi-projeto**, **login por sessão `HttpOnly` (`bcrypt`)**, **controle de acesso em 3 roles (`admin`, `suporte`, `cliente`)**, **prompts adaptados à audiência**, **origem configurável (Local ou Nuvem S3/GCS com credenciais Fernet)** e **Dashboard de Analytics**.

## Arquitetura resumida

- **Backend:** Python 3.12+, FastAPI (SSE streaming), `psycopg` + `pgvector` + `unaccent`, `pwdlib[bcrypt]`, `cryptography` (Fernet), `uv`, `pyright` (`strict`) e `ruff`.
- **Embeddings:** `bge-m3` (1024 dimensões) local via Ollama (zero consumo de cota de API na indexação).
- **Geração (LLM):** **Gemini (free tier)** como provedor padrão (com rotação dinâmica de chave pela interface Admin), abstenção rápida (*short-circuit*) antes do LLM e fallback opcional para Ollama local.
- **Frontend:** Vue 3 + Vite + TypeScript estrito + Pinia + `markdown-it` + `DOMPurify` + `mermaid` sob demanda.

## Passo a passo do zero

### 1. Subir infraestrutura (PostgreSQL + pgvector e Ollama `bge-m3`)

```bash
docker compose up -d
docker compose exec -T ollama ollama pull bge-m3
```

### 2. Instalar dependências Python e configurar `.env`

```bash
uv sync --python 3.12
cp .env.example .env
# Gerar chave mestra Fernet para APP_SECRET_KEY se ainda não tiver gerado:
uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

### 3. Aplicar migrações, validar ambiente e criar primeiro `admin`

```bash
uv run rag db migrate
uv run rag doctor
uv run rag users create-admin --email admin@empresa.com --name "Administrador"
```

### 4. Indexar o projeto inicial e testar a busca híbrida

```bash
uv run rag inventory --project projeto-principal
uv run rag ingest --project projeto-principal
uv run rag stats --project projeto-principal
uv run rag eval retrieval --project projeto-principal
uv run rag search "como cadastrar um novo cliente?" --project projeto-principal --profile cliente --explain
```

### 5. Rodar API e Frontend em desenvolvimento

Terminal 1 (API FastAPI em `http://127.0.0.1:8000`):

```bash
uv run rag serve --reload
```

Terminal 2 (Frontend Vue em `http://localhost:5173`):

```bash
cd web
npm install
npm run dev
```

Acesse `http://localhost:5173`, entre com a conta `admin` criada no passo 3 e vá em **Configurações → Provedor de IA (Gemini)** para cadastrar e testar sua chave gratuita do Google AI Studio (sem precisar reiniciar o servidor). Na aba **Origem dos Documentos**, você também pode apontar cada projeto para uma pasta local ou para um bucket **S3 / Compatível** ou **Google Cloud Storage**.

## Verificações de qualidade e testes

```bash
# Backend
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv run pytest

# Frontend
cd web
npm run typecheck
npm test
npm run build
```

## Documentação detalhada por etapa

Consulte [00-visao-geral.md](00-visao-geral.md) e as etapas `01` a `09` na raiz do repositório.
