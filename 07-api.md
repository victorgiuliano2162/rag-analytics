# Etapa 07: API (FastAPI + SSE + Telemetria)

**Objetivo:** expor o pipeline RAG e a camada de autenticação/gestão (etapa 06b) como uma API HTTP tipada, protegida por sessão `HttpOnly` e RBAC, com resposta em streaming e gravação estruturada de telemetria (`query_logs`) para a dashboard de analytics.

**Duração estimada:** 2 sessões.

## Endpoints

### Autenticação e sessão

| Método e rota | Acesso | Função |
|---|---|---|
| `POST /api/auth/login` | Público | Valida e-mail/senha, grava sessão no Postgres e define cookie `HttpOnly` (`rag_session`) |
| `POST /api/auth/logout` | Autenticado | Apaga sessão no Postgres e limpa o cookie |
| `GET /api/auth/me` | Autenticado | Dados do usuário atual, `role` e lista de projetos autorizados |
| `POST /api/auth/change-password` | Autenticado | Altera a própria senha e revoga demais sessões |

### Chat, documentos e feedback

| Método e rota | Acesso | Função |
|---|---|---|
| `POST /api/chat` | Autenticado (escopo do projeto) | Recebe pergunta + `project_slug` e devolve stream SSE (`sources`, `token`, `diagram`, `done`, `error`) |
| `GET /api/chunks/{id}` | Autenticado (valida `project_id` + `visibility`) | Texto completo de um trecho citado, com metadados e lista de imagens |
| `GET /api/media/{project_slug}/{path:path}` | Autenticado (valida acesso ao projeto + `visibility` da imagem) | Serve prints/imagens extraídos dos `.docx` com proteção contra *path traversal* |
| `GET /api/projects` | Autenticado | Lista projetos autorizados (`admin`/`suporte`: todos; `cliente`: vinculados) |
| `GET /api/projects/{slug}/documents` | Autenticado (escopo do projeto) | Documentos indexados do projeto (filtra `visibility='public'` para `cliente`) |
| `POST /api/feedback` | Autenticado (dono da `query_id`) | Registra polegar para cima (`1`) ou para baixo (`-1`) e comentário opcional em `query_logs` |
| `GET /api/health` | Público (básico) / `admin`,`suporte` (detalhado) | Banco, Ollama e provedor de LLM configurado |

### Gestão de projetos, usuários e chave Gemini

| Método e rota | Acesso | Função |
|---|---|---|
| `POST /api/projects` | `admin`, `suporte` | Cria novo projeto e estrutura inicial de pasta |
| `PATCH /api/projects/{slug}` | `admin`, `suporte` | Atualiza nome, descrição ou status |
| `DELETE /api/projects/{slug}` | `admin` | Exclui ou arquiva projeto (com registro em `audit_logs`) |
| `POST /api/projects/{slug}/reindex` | `admin`, `suporte` | Dispara reindexação em segundo plano para o projeto |
| `GET /api/projects/{slug}/reindex/status` | `admin`, `suporte` | Estado da reindexação do projeto |
| `GET /api/users` | `admin`, `suporte` | Lista usuários (`admin`: todos; `suporte`: apenas `cliente`) |
| `POST /api/users` | `admin`, `suporte` | Cria conta (`admin`: qualquer role; `suporte`: apenas `cliente`) e vínculos de projeto |
| `PATCH /api/users/{id}` | `admin`, `suporte` | Altera dados, status `is_active`, vínculos de projeto (`admin` também altera roles) |
| `GET /api/projects/{slug}/source` | `admin`, `suporte` | Origem configurada do projeto (`local`/`s3`/`gcs`), metadados não sensíveis e `credentials_hint` mascarado |
| `POST /api/projects/{slug}/source/test` | `admin` | Testa acesso à pasta local ou conexão/listagem no bucket de nuvem sem gravar |
| `PUT /api/projects/{slug}/source` | `admin` | Configura origem (`local` ou nuvem), criptografa credenciais em `app_secrets` e registra em `audit_logs` |
| `GET /api/admin/settings/gemini` | `admin` | Status mascarado da chave ativa (`key_hint`, origem `db`/`env`, modelo, último editor) |
| `POST /api/admin/settings/gemini/test` | `admin` | Testa conectividade de uma chave candidata sem gravar |
| `PUT /api/admin/settings/gemini` | `admin` | Valida, criptografa, persiste, registra auditoria e executa *hot-reload* da chave Gemini |
| `GET /api/admin/audit-logs` | `admin` | Histórico recente de ações administrativas |

*(Os endpoints `/api/analytics/*` da dashboard são adicionados na etapa 08b.)*

## Contrato do `POST /api/chat`

Requisição:

```json
{
  "project_slug": "projeto-principal",
  "question": "Como funciona a aprovação de pagamento?",
  "prompt_profile": "cliente",
  "history": [],
  "filters": { "source_types": ["docx", "mermaid"] }
}
```

Regras de segurança da requisição:

- `project_slug` é validado pelo backend contra os projetos autorizados do usuário.
- `prompt_profile` é opcional:
  - para `cliente`, o backend **força** `prompt_profile = "cliente"` e `allowed_visibilities = ("public",)` (mesmo que o cliente tente enviar `"suporte"`);
  - para `suporte` e `admin`, o padrão é `"suporte"` (`public` + `internal`), podendo escolher `"cliente"` para pré-visualizar a experiência do cliente.
- `history` fica vazio até a etapa 09.

Resposta: `text/event-stream` com eventos nesta ordem:

```
event: sources
data: {"sources":[{"n":1,"chunk_id":12,"title":"Cadastro de Cliente > Novo cliente","doc":"cadastro-cliente","type":"docx","visibility":"public","snippet":"...","score":0.031,"cosine_sim":0.78,"images":[{"url":"/api/media/projeto-principal/cadastro-cliente/img1.png","alt":"Tela de cadastro"}]}]}

event: token
data: {"text":"Para cadastrar um cliente, acesse o menu Cadastros > Clientes "}

event: diagram
data: {"chunk_id":44,"mermaid":"flowchart TD\n  A --> B"}

event: done
data: {"query_id":1042,"used":[1,3],"abstained":false,"short_circuited":false,"profile":"cliente","metrics":{"provider":"gemini","model":"gemini-2.5-flash","ttft_ms":950,"total_ms":3400}}

event: error
data: {"query_id":1042,"code":"llm_rate_limited","message":"Cota do provedor esgotada."}
```

Pontos de projeto:

- O evento `sources` sai **assim que a recuperação termina**, antes do LLM começar. Em CPU, o usuário passa a ver algo útil em poucos segundos, mesmo com o LLM lento.
- `query_id` retornado no evento `done` conecta o botão de feedback (`POST /api/feedback`) diretamente ao registro em `query_logs`.
- Todos os payloads são modelos Pydantic. O OpenAPI gerado alimenta os tipos do front (etapa 08).

## Telemetria para Analytics (`migrations/003_analytics.sql`)

A API grava cada consulta em `query_logs` reaproveitando o `question_embedding` já calculado na busca (custo extra zero):

```sql
CREATE TABLE query_logs (
  id                   bigserial PRIMARY KEY,
  created_at           timestamptz NOT NULL DEFAULT now(),
  project_id           integer NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  user_id              integer REFERENCES users(id) ON DELETE SET NULL,
  user_role            text NOT NULL CHECK (user_role IN ('admin', 'suporte', 'cliente')),
  prompt_profile       text NOT NULL CHECK (prompt_profile IN ('cliente', 'suporte')),
  question             text NOT NULL,
  question_embedding   vector(1024),
  keywords             text[] NOT NULL DEFAULT '{}',  -- termos normalizados sem stopwords (nuvem de palavras)
  retrieved_chunk_ids  bigint[] NOT NULL DEFAULT '{}',
  cited_chunk_ids      bigint[] NOT NULL DEFAULT '{}',
  cited_doc_ids        integer[] NOT NULL DEFAULT '{}',
  provider             text,                          -- gemini | ollama | short_circuit
  model                text,
  ttft_ms              integer,
  total_ms             integer,
  abstained            boolean NOT NULL DEFAULT false,
  error_code           text,
  feedback             smallint CHECK (feedback IN (-1, 1)),
  feedback_comment     text
);

CREATE INDEX query_logs_created_idx ON query_logs (created_at DESC);
CREATE INDEX query_logs_project_created_idx ON query_logs (project_id, created_at DESC);
CREATE INDEX query_logs_role_idx ON query_logs (user_role);
CREATE INDEX query_logs_keywords_gin_idx ON query_logs USING gin (keywords);
```

## Passos

### 1. Estrutura, ciclo de vida e dependências

- [ ] `api.py` (ou submódulo `api/` com roteadores `auth.py`, `chat.py`, `projects.py`, `users.py`, `settings.py`) com *lifespan*: abrir pool do Postgres, carregar chave ativa do Gemini (`get_gemini_config`) e criar cliente HTTP do Ollama (para embeddings `bge-m3`). *(Se o fallback local Ollama de LLM estiver habilitado, aquecer opcionalmente com `keep_alive`.)*
- [ ] Dependências FastAPI para `get_current_user` (valida cookie `rag_session`), `require_roles(...)`, `Settings`, pool, `LLM` e função de recuperação.
- [ ] Middleware/dependência de proteção CSRF para requisições autenticadas mutáveis (`Origin` + cabeçalho `X-Requested-With`).

### 2. Endpoint de chat e gravação de telemetria

- [ ] Pipeline: autenticar → validar acesso ao `project_slug` → resolver `prompt_profile` e `allowed_visibilities` → validar tamanho da pergunta (ex.: máx. 1000 caracteres) → gerar embedding da pergunta → busca híbrida filtrada + *cap* por documento + *Small-to-Big* → verificar `should_short_circuit`:
  - **se disparar:** emitir `sources` (vazio ou informativo), gravar `query_logs` (`abstained=True`, `provider="short_circuit"`) e emitir `done` imediato sem consumir cota do Gemini;
  - **caso contrário:** emitir `sources` → montar prompt do perfil → `llm.generate` → eventos `token` → pós-processar → `diagram` (se houver) → gravar `query_logs` (incluindo `question_embedding` e `keywords` extraídas sem stopwords) → evento `done` com `query_id`.
- [ ] Respostas com `StreamingResponse` e cabeçalhos para evitar buffer (`Cache-Control: no-cache`, `X-Accel-Buffering: no`).
- [ ] Detectar desconexão do cliente e **cancelar** a geração (poupa CPU e cota).
- [ ] Em `GET /api/chunks/{id}`, validar explicitamente se o usuário tem acesso ao `project_id` e à `visibility` daquele chunk antes de devolvê-lo (prevenção de IDOR).

### 3. Concorrência

- [ ] Para o **Gemini (padrão)**, o limitador da etapa 06 controla o RPM/concorrência e devolve erro tratado (`429 busy` ou `llm_rate_limited`) quando a fila/cota saturar.
- [ ] *(Se o fallback Ollama em CPU estiver ativo)* usar semáforo de 1 geração simultânea no provedor local para não travar a máquina.

### 4. Erros

- [ ] Mapa de códigos estáveis: `retrieval_failed`, `llm_unavailable`, `llm_rate_limited`, `llm_auth_failed`, `llm_blocked`, `timeout`, `internal`.
- [ ] Erros durante o stream saem como evento `error` (e registram `error_code` em `query_logs`), não como exceção solta.

### 5. Administração e rotação de chave

- [ ] Reindexação roda em tarefa de segundo plano por projeto: primeiro sincroniza os arquivos via `CorpusSource.sync()` (pasta local ou nuvem S3/GCS), depois executa a ingestão incremental, com trava para evitar duas reindexações simultâneas do mesmo projeto e estado consultável.
- [ ] Configuração da origem de arquivos (`PUT /api/projects/{slug}/source`) e rotação de chave Gemini (`PUT /api/admin/settings/gemini`) restritas a `admin`, com teste de conexão opcional, criptografia Fernet e registro em `audit_logs`.

### 6. Operação local

- [ ] CORS liberando apenas a origem do servidor de desenvolvimento do Vite com `allow_credentials=True` (ou usar proxy do Vite para mesma origem).
- [ ] Log estruturado por requisição (sem senhas, cookies ou chaves de API).
- [ ] Comando `rag serve` (uvicorn).

### 7. Testes

- [ ] Cliente de teste (`httpx.AsyncClient`) com `LLM` falso:
  - fluxo completo login → `GET /api/auth/me` → `POST /api/chat` (valida sequência `sources`, `token`, `done` e gravação em `query_logs`) → `POST /api/feedback` → logout;
  - isolamento de acesso: `cliente` recebe 403 ao pedir outro projeto, `chunk_id` de outro projeto ou `chunk_id` com `visibility='internal'`;
  - força de perfil: `cliente` enviando `prompt_profile="suporte"` continua recebendo prompt `cliente` e apenas fontes `public`;
  - RBAC administrativo: `suporte` pode criar `cliente` e projeto, mas recebe 403 ao tentar excluir projeto, criar `admin` ou rotacionar chave Gemini;
  - rotação de chave Gemini por `admin` recarrega o provedor e não retorna a chave em claro.
- [ ] Teste de cancelamento: desconectar no meio do stream interrompe o gerador.
- [ ] Teste de contrato: o OpenAPI gerado não muda sem querer (guardar um snapshot).

## Entregáveis

- Migração `003_analytics.sql`.
- Rotas da API, modelos Pydantic de entrada/saída, dependências de Auth/RBAC e `rag serve`.
- Documentação automática em `/docs` (Swagger) e esquema OpenAPI exportável.
- Suíte de testes da API e de segurança/RBAC.

## Marco M6

- Autenticado com cookie de sessão, `POST /api/chat` devolve `sources`, `token`s e `done` (com `query_id`) e grava o registro em `query_logs`, em ambos os provedores.
- Testes de isolamento multi-projeto, visibilidade `internal` e RBAC das 3 roles passam.
- Cancelar a requisição interrompe a geração; segunda requisição simultânea em CPU recebe `busy` ou entra na fila sem derrubar o servidor.

## Armadilhas

- **IDOR em `GET /api/chunks/{id}`:** esquecer de validar `project_id` e `visibility` no endpoint de detalhes do chunk permite que um `cliente` leia documentos internos ou de outros projetos variando o ID numérico.
- **Buffer de proxy ou de servidor** faz o stream chegar de uma vez só. Ao testar atrás de proxy reverso, desative o buffering.
- **`EventSource` do navegador só faz GET.** Como o chat é `POST`, o front usa `fetch` com leitura do corpo em stream (ver etapa 08).
- **Pool de conexões esgotado** por streams longos: não segure a conexão do banco durante a geração; devolva-a depois da recuperação e abra outra rapidamente só ao gravar `query_logs`.
- **Segredos em logs:** nunca logue a chave do Gemini, senhas ou o cookie `rag_session`.

## Próxima etapa

`08-frontend-vue.md`
