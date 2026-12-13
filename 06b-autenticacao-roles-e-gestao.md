# Etapa 06b: Autenticação, roles e gestão da plataforma

**Objetivo:** implementar a camada de segurança e administração antes de expor a API: login com sessão server-side no Postgres, controle de acesso baseado em 3 roles (`admin`, `suporte`, `cliente`), gestão de usuários/projetos e armazenamento criptografado com rotação da chave de API do Gemini.

**Duração estimada:** 2 a 3 sessões.

## Por que sessão server-side (cookie `HttpOnly`) em vez de JWT

Como a aplicação já usa PostgreSQL e tem backend FastAPI + frontend Vue servidos sob a mesma origem (via proxy do Vite em dev e proxy reverso em produção), **sessões server-side com token opaco em cookie `HttpOnly`** são mais simples e mais seguras que JWT:

| Critério | Sessão server-side (`HttpOnly` + Postgres) | JWT stateless |
|---|---|---|
| Revogação imediata (logout, desativar usuário, trocar role/projeto) | Instantânea (`DELETE FROM sessions`) | Exige refresh token + blocklist (recria estado no banco) |
| Proteção contra roubo via XSS | Cookie `HttpOnly` não é acessível por JS | Se salvo em `localStorage`, vulnerável a XSS |
| Complexidade de implementação em Python | `secrets.token_urlsafe(32)` + `hashlib.sha256` + SQL | Bibliotecas JWT, rotação de segredo, refresh flow, skew de relógio |
| Compatibilidade com `POST /api/chat` (SSE via `fetch`) | Nativa (navegador envia o cookie automaticamente) | Exige injetar header `Authorization` manualmente |

## Matriz de permissões (RBAC)

| Recurso / Ação | `admin` | `suporte` | `cliente` |
|---|:---:|:---:|:---:|
| Consultar chat e fontes no(s) projeto(s) permitido(s) | ✔ | ✔ | ✔ |
| Enxergar e consultar **todos** os projetos | ✔ | ✔ | ✘ |
| Pesquisar documentos `visibility = 'internal'` | ✔ | ✔ | ✘ |
| Usar perfil de prompt `suporte` (técnico) | ✔ | ✔ | ✘ |
| Usar perfil de prompt `cliente` (pré-visualização ou padrão) | ✔ | ✔ | ✔ (obrigatório) |
| Criar e editar projetos / disparar reindexação | ✔ | ✔ | ✘ |
| Excluir ou desativar projetos | ✔ | ✘ | ✘ |
| Criar, editar e desativar contas `cliente` + vincular projetos | ✔ | ✔ | ✘ |
| Criar, editar ou desativar contas `suporte` e `admin` | ✔ | ✘ | ✘ |
| Alterar a role de qualquer usuário | ✔ | ✘ | ✘ |
| Rotacionar chave de API do Gemini, configurar origem de arquivos/credenciais de nuvem e configurações globais | ✔ | ✘ | ✘ |
| Acessar Dashboard de Analytics (etapa 08b) | ✔ | ✔ | ✘ |

## Passos

### 1. Esquema do banco (`migrations/002_auth_and_secrets.sql`)

```sql
CREATE TABLE users (
  id             serial PRIMARY KEY,
  email          text UNIQUE NOT NULL,
  name           text NOT NULL,
  password_hash  text NOT NULL,
  role           text NOT NULL CHECK (role IN ('admin', 'suporte', 'cliente')),
  is_active      boolean NOT NULL DEFAULT true,
  created_at     timestamptz NOT NULL DEFAULT now(),
  updated_at     timestamptz NOT NULL DEFAULT now(),
  last_login_at  timestamptz
);

-- Vínculo N:N de usuários cliente a projetos (mesmo que inicialmente seja 1 projeto por cliente)
CREATE TABLE user_projects (
  user_id     integer NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  project_id  integer NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  PRIMARY KEY (user_id, project_id)
);

CREATE TABLE sessions (
  token_hash    text PRIMARY KEY,          -- sha256(token_opaco) em hex
  user_id       integer NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_at    timestamptz NOT NULL DEFAULT now(),
  expires_at    timestamptz NOT NULL,
  last_seen_at  timestamptz NOT NULL DEFAULT now(),
  user_agent    text NOT NULL DEFAULT '',
  ip_address    text NOT NULL DEFAULT ''
);

CREATE TABLE project_sources (
  project_id     integer PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
  source_kind    text NOT NULL DEFAULT 'local'
                 CHECK (source_kind IN ('local', 's3', 'gcs')),
  -- Apenas metadados NÃO sensíveis:
  -- local: {"path": "projeto-principal"} (relativo a CORPUS_DIR)
  -- s3:    {"bucket": "...", "prefix": "docs/", "region": "us-east-1", "endpoint_url": "..."}
  -- gcs:   {"bucket": "...", "prefix": "docs/"}
  source_config  jsonb NOT NULL DEFAULT '{}'::jsonb,
  updated_by     integer REFERENCES users(id) ON DELETE SET NULL,
  updated_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE app_secrets (
  key              text PRIMARY KEY,       -- ex.: 'gemini_api_key', 'project:1:source_credentials'
  encrypted_value  bytea NOT NULL,         -- criptografado com Fernet (APP_SECRET_KEY)
  key_hint         text NOT NULL,          -- ex.: '...x9K2', 'AKIA...9X2Q', 'sa@...gserviceaccount.com'
  metadata         jsonb NOT NULL DEFAULT '{}'::jsonb, -- ex.: {"model": "..."}
  updated_by       integer REFERENCES users(id) ON DELETE SET NULL,
  updated_at       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE audit_logs (
  id             bigserial PRIMARY KEY,
  created_at     timestamptz NOT NULL DEFAULT now(),
  actor_user_id  integer REFERENCES users(id) ON DELETE SET NULL,
  action         text NOT NULL,            -- ex.: user.create, project.delete, secret.rotate
  target_type    text NOT NULL,            -- user | project | secret
  target_id      text NOT NULL,
  details        jsonb NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX sessions_user_idx ON sessions (user_id);
CREATE INDEX sessions_expires_idx ON sessions (expires_at);
CREATE INDEX audit_logs_created_idx ON audit_logs (created_at DESC);
```

- [ ] Aplicar a migração via `rag db migrate`.

### 2. Hash de senhas com `bcrypt` (`auth/passwords.py`)

- [ ] Usar **`bcrypt`** via `pwdlib[bcrypt]` (`BcryptHasher`) para armazenar `users.password_hash`.
- [ ] Política de senha: entre 10 e 72 bytes (atenção ao limite nativo de 72 bytes do `bcrypt`; rejeitar senhas acima disso ou validar claramente no Pydantic) e normalização de e-mail (`strip().lower()`).
- [ ] Em caso de usuário inexistente no login, executar uma verificação *dummy* de hash (tempo constante) para evitar enumeração de e-mails por diferença de latência.

> **Por que `bcrypt` para senhas e Fernet/AES-256-GCM para API keys?**  
> `bcrypt` é um hash unidirecional (irreversível) — ideal para senhas, pois nunca precisamos recuperar o texto original. Já a chave de API do Gemini inserida pela interface precisa ser **recuperada em texto plano** pelo backend para autenticar nas chamadas ao Google; por isso ela é protegida com criptografia simétrica autenticada (**Fernet / AES-256-GCM**, passo 5) e chave mestra fora do banco (`APP_SECRET_KEY`).

### 3. Sessões e cookies (`auth/sessions.py`)

- [ ] **Criação de sessão:** gerar token com `secrets.token_urlsafe(32)`, gravar apenas `hashlib.sha256(token.encode()).hexdigest()` na tabela `sessions` com `expires_at = now() + SESSION_TTL_HOURS`.
- [ ] **Atributos do cookie `rag_session`:**
  - `httponly=True`
  - `samesite="lax"`
  - `secure=settings.cookie_secure` (`False` apenas em desenvolvimento HTTP local; `True` em produção HTTPS)
  - `path="/api"`
  - `max_age=settings.session_ttl_hours * 3600`
- [ ] **Validação:** calcular `sha256` do cookie recebido, buscar sessão válida (`expires_at > now()`) associada a usuário ativo (`users.is_active = true`).
- [ ] **Revogação automática:**
  - `logout` apaga a sessão atual;
  - alterar senha, desativar usuário, mudar role ou remover vínculo de projeto apaga **todas** as sessões daquele usuário (`DELETE FROM sessions WHERE user_id = ...`).
- [ ] **Limpeza de sessões expiradas:** rotina simples na criação de login ou tarefa periódica (`DELETE FROM sessions WHERE expires_at < now()`).
- [ ] **Proteção CSRF:** além de `SameSite=Lax`, validar `Origin` (quando presente) em requisições mutáveis (`POST`, `PUT`, `PATCH`, `DELETE`) ou exigir o cabeçalho `X-Requested-With: fetch` enviado pelo cliente Vue.
- [ ] **Proteção contra força bruta no login:** limitador simples em memória por `(ip, email)` (ex.: máximo de 5 tentativas falhas a cada 15 minutos, respondendo HTTP 429).

### 4. Regras de autorização (`auth/rbac.py`)

Implementar funções puras e testáveis (usadas depois como dependências do FastAPI na etapa 07):

- [ ] `require_roles(*roles)`: verifica se o usuário autenticado possui uma das roles permitidas (caso contrário, HTTP 403).
- [ ] `resolve_project_scope(user, project_slug)`:
  - `admin` e `suporte`: podem acessar qualquer projeto ativo.
  - `cliente`: valida existência de `(user.id, project.id)` em `user_projects`; caso contrário, HTTP 403 (nunca vazar se um projeto de terceiros existe ou não).
- [ ] `resolve_rag_context(user, requested_profile)`:
  - `cliente`: **sempre** retorna `allowed_visibilities=('public',)` e `prompt_profile='cliente'`, ignorando ou rejeitando qualquer tentativa de pedir `suporte`.
  - `suporte` e `admin`: padrão `allowed_visibilities=('public', 'internal')` e `prompt_profile='suporte'`; se enviarem `requested_profile='cliente'` (modo pré-visualização), aplica `allowed_visibilities=('public',)` e `prompt_profile='cliente'`.
- [ ] `can_manage_user(actor, target_role, new_role)`:
  - `admin`: pode criar/editar/desativar qualquer usuário e alterar roles (impedir que o último `admin` ativo desative a si mesmo ou rebaixe a própria role).
  - `suporte`: só pode criar/editar/desativar usuários cujo papel atual e novo sejam `cliente` (e gerenciar seus vínculos em `user_projects`).

### 5. Gestão segura e rotação da chave Gemini (`auth/secrets.py`)

- [ ] Usar `cryptography.fernet.Fernet(settings.app_secret_key)` para criptografar e descriptografar o valor em `app_secrets`.
- [ ] Funções principais:
  - `get_gemini_config(conn)` → lê `gemini_api_key` de `app_secrets`; se não existir, faz fallback para `settings.gemini_api_key` e `settings.gemini_model` do `.env`.
  - `get_gemini_status(conn)` → devolve `{configured, source: "db"|"env"|"none", key_hint, model, updated_at, updated_by}` — **nunca** devolve o valor descriptografado.
  - `rotate_gemini_key(conn, actor, new_api_key, model, validate=True)`:
    1. exige `actor.role == "admin"`;
    2. se `validate=True`, chama `validate_api_key(new_api_key, model)` antes de gravar (se falhar, aborta sem sobrescrever a chave atual);
    3. gera `key_hint = f"...{new_api_key[-4:]}"`;
    4. criptografa com Fernet e faz `UPSERT` em `app_secrets`;
    5. grava registro em `audit_logs` (`action="secret.rotate"`, `target_id="gemini_api_key"`, sem incluir a chave em `details`);
    6. chama `await gemini_llm.reload(new_api_key, model)` para aplicar imediatamente sem reiniciar a API.

### 5b. Gestão segura da origem de arquivos (Local / Nuvem) em `auth/secrets.py`

- [ ] **Origem `local`:** validar com `Path.resolve()` que o caminho configurado permanece estritamente dentro de `CORPUS_DIR` (bloqueio contra *path traversal* como `../../etc`).
- [ ] **Origem em nuvem (`s3` ou `gcs`):**
  - metadados públicos (`bucket`, `prefix`, `region`, `endpoint_url`) ficam em `project_sources.source_config`;
  - credenciais sensíveis (ex.: JSON `{access_key_id, secret_access_key}` para S3 ou JSON da *service account* para GCS) são criptografadas com **Fernet (`APP_SECRET_KEY`)** e gravadas em `app_secrets` sob a chave `project:<project_id>:source_credentials`, salvando apenas `key_hint` mascarado;
  - ao trocar um projeto de nuvem de volta para `local`, remover a credencial correspondente de `app_secrets` (ou limpar explicitamente);
  - recomendar uso de credenciais de nuvem com permissão **somente leitura (`read-only`)** no bucket/prefixo;
  - toda alteração grava um evento em `audit_logs` (`action = "project_source.update"`, sem jamais gravar credenciais em `details`).

### 6. Comandos de CLI (bootstrap e manutenção)

| Comando | Função |
|---|---|
| `rag users create-admin --email E --name N` | Cria o primeiro usuário `admin` (solicita senha interativamente sem eco) |
| `rag users reset-password --email E` | Redefine senha via terminal e revoga sessões ativas |
| `rag projects create --slug S --name N` | Cria projeto no banco e estrutura inicial em `corpus/<slug>/` |

### 7. Testes

- [ ] Hash e verificação de senha com `bcrypt` (correta, incorreta, usuário inativo, limite de 72 bytes).
- [ ] Ciclo completo de sessão: criar → validar → expirar → revogar ao desativar usuário ou trocar role.
- [ ] Matriz RBAC completa:
  - `cliente` bloqueado em projetos não vinculados, rotas de gestão, rotação de chave, analytics e perfil `suporte`;
  - `suporte` autorizado em projetos, clientes e analytics, mas bloqueado (403) ao tentar criar/alterar `admin`/`suporte`, excluir projeto ou rotacionar chave Gemini;
  - `admin` autorizado em tudo, exceto remover/rebaixar o último `admin` ativo.
- [ ] Criptografia e rotação da chave Gemini: valor salvo no banco é ilegível em texto plano; `get_gemini_status` devolve apenas `key_hint`; falha na validação mantém a chave antiga ativa; rotação bem-sucedida recarrega o cliente e gera `audit_logs`.
- [ ] Origem de arquivos (Local/Nuvem): `LocalSource` bloqueia *path traversal* fora de `CORPUS_DIR`; credenciais S3/GCS ficam ilegíveis em texto plano no banco e nunca são retornadas em claro pela API; `suporte` é bloqueado (403) ao tentar alterar origem/credenciais de nuvem.

## Entregáveis

- Migração `002_auth_and_secrets.sql`.
- Módulo `src/rag/auth/` (`passwords.py`, `sessions.py`, `rbac.py`, `secrets.py`).
- Comandos CLI de bootstrap (`rag users`, `rag projects`).
- `docs/decisoes/ADR-005-autenticacao-e-rbac.md` (justificativa da sessão server-side vs JWT, matriz de permissões e criptografia da chave Gemini).

## Marco M5b

- Primeiro `admin` criado via CLI; suíte de testes de autenticação, RBAC e rotação de chave Gemini passando 100%.
- Nenhum segredo (senha, token de sessão em claro ou chave Gemini) aparece em logs ou no banco sem hash/criptografia.

## Armadilhas

- **Salvar o token de sessão em texto plano no Postgres:** se houver vazamento de backup do banco, sessões ativas seriam sequestradas. Guarde sempre apenas o `sha256`.
- **`Secure=True` em localhost HTTP:** impede o navegador de enviar o cookie durante o desenvolvimento local. Controle por `COOKIE_SECURE=false` em `.env` local e `true` em produção HTTPS.
- **Confiar no `project_id` ou `prompt_profile` vindo do frontend:** o backend deve **sempre** revalidar contra a sessão e a role do usuário a cada requisição.
- **Rotacionar chave inválida e derrubar o serviço:** valide a chave candidata antes de substituir o registro ativo no banco.
- **Perder acesso admin:** bloqueie a remoção ou rebaixamento do último usuário `admin` ativo.

## Próxima etapa

`07-api.md`
