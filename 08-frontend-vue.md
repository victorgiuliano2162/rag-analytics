# Etapa 08: Frontend (Vue 3)

**Objetivo:** construir a interface web autenticada com: tela de login, chat multi-projeto em streaming (com fontes clicáveis, diagramas Mermaid e perfil de resposta adequado à role), e telas de gestão de projetos, usuários e rotação da chave de API do Gemini conforme as permissões de cada role.

**Duração estimada:** 4 a 6 sessões.

## Stack

- Vue 3 (Composition API, `<script setup>`), Vite, TypeScript estrito.
- Pinia para estado; Vue Router com guardas de autenticação e role.
- `markdown-it` para renderizar markdown, `DOMPurify` para sanitizar o HTML resultante.
- `mermaid` para os diagramas, carregado sob demanda.
- Vitest para testes de unidade.
- Tipos do cliente gerados a partir do OpenAPI da API (por exemplo, com `openapi-typescript`), para manter a tipagem de ponta a ponta.

## Rotas e visibilidade por role

| Rota | View | Acesso |
|---|---|---|
| `/login` | `LoginView` | Público (redireciona para `/` se já autenticado) |
| `/` (ou `/p/:slug`) | `ChatView` | `admin`, `suporte`, `cliente` |
| `/admin/projects` | `ProjectsAdminView` | `admin`, `suporte` (exclusão só `admin`) |
| `/admin/users` | `UsersAdminView` | `admin`, `suporte` (`suporte` gerencia apenas `cliente`) |
| `/admin/settings` | `SettingsView` | `admin` (abas: Provedor de IA, Origem dos Documentos Local/Nuvem e Auditoria) |
| `/analytics` | `AnalyticsView` | `admin`, `suporte` (implementada na etapa 08b) |

## Passos

### 1. Projeto

- [ ] `npm create vue@latest` em `web/`, marcando TypeScript, Router, Pinia, Vitest e ESLint.
- [ ] `strict: true` no `tsconfig` e *scripts* `typecheck`, `lint`, `test`.
- [ ] Proxy do Vite para `/api` apontando para a API local (mesma origem no navegador: evita CORS e faz o cookie `HttpOnly` funcionar nativamente).
- [ ] Cliente HTTP base (`api/http.ts`) enviando `credentials: "include"` e cabeçalho `X-Requested-With: fetch` em métodos mutáveis, tratando HTTP 401 (sessão expirada → redireciona para `/login`).
- [ ] Script que gera os tipos a partir do OpenAPI da API e falha o CI local se estiverem desatualizados.

### 2. Autenticação e seleção de projeto (`stores/auth.ts`, `stores/projects.ts`)

- [ ] `stores/auth.ts`:
  - Estado: `user` (`id`, `name`, `email`, `role`), `projects` autorizados, `initialized`.
  - Ações: `fetchMe`, `login`, `logout`, `changePassword`.
  - Helpers de permissão alinhados ao backend: `isAdmin`, `isSupportOrAdmin`, `canRotateKeys`, `canDeleteProjects`, `canAccessAnalytics`.
- [ ] Guardas do Vue Router:
  - Carrega `fetchMe()` na inicialização; rotas protegidas exigem sessão válida; rotas restritas por `meta.roles` redirecionam com aviso caso o usuário não tenha permissão.
- [ ] `stores/projects.ts`:
  - Mantém o `activeProjectSlug` (persistido na URL ou `sessionStorage`).
  - Se o usuário for `cliente` com apenas 1 projeto, abre direto no chat daquele projeto sem poluir a barra com seletor; se tiver mais de 1 (ou for `admin`/`suporte`), exibe o seletor de projeto no cabeçalho.
  - Para `admin` e `suporte`, disponibiliza um alternador de **Modo de resposta**: `Técnico (Suporte)` vs `Pré-visualizar como Cliente`, permitindo validar exatamente o que o cliente vê.

### 3. Cliente de streaming (`api/chatStream.ts`)

- [ ] Usar `fetch` com `POST`, `credentials: "include"`, `X-Requested-With: fetch` e ler `response.body` como *stream*.
- [ ] Enviar `project_slug` e (para `admin`/`suporte`) `prompt_profile`.
- [ ] Parser dos eventos `sources`, `token`, `diagram`, `done` (capturando `query_id`), `error`, tipados pelas definições geradas.
- [ ] `AbortController` para o botão **Parar**, que também cancela a geração no backend.
- [ ] Tratar `busy` (429 antes do stream) com mensagem amigável e opção de tentar de novo, e `401` (sessão expirada) redirecionando para login.

### 4. Estado do chat (`stores/chat.ts`)

- [ ] Lista de mensagens (`user`/`assistant`) separada por projeto ativo, cada uma com `queryId`, texto acumulado, fontes, diagrama, perfil usado, estado (`waiting_sources`, `reading`, `generating`, `done`, `error`) e métricas.
- [ ] Ações: `ask`, `stop`, `retry`, `clear`, `sendFeedback`.
- [ ] Texto acumulado via *buffer* por quadro de animação, para não renderizar markdown a cada token.

### 5. Componentes de Chat e Layout

| Componente | Responsabilidade |
|---|---|
| `AppShell` | Barra lateral/topo adaptada à role (Chat, Projetos, Usuários, Analytics, Configurações, menu do usuário/Sair) e seletor de projeto |
| `LoginView` | Formulário de e-mail/senha com feedback claro de erro e bloqueio temporário (429) |
| `ChatView` | Layout: cabeçalho com projeto ativo (e alternador Técnico/Cliente para `admin`/`suporte`), lista de mensagens, painel de fontes, campo de entrada |
| `MessageList` / `MessageBubble` | Mensagens; renderiza markdown sanitizado + selo do perfil usado |
| `ChatInput` | Enviar (Enter), nova linha (Shift+Enter), Parar |
| `CitationChip` | Transforma `[n]` no texto em botão que destaca a fonte |
| `SourcesPanel` / `SourceCard` | Título (`doc_title` + `heading_path`), documento, tipo, selo `Interno` (visível só para `suporte`/`admin`), trecho, **miniaturas/visualizador dos prints extraídos do `.docx`** (`images`, útil para o `cliente` ver telas e menus) e “ver trecho completo” via `/api/chunks/{id}` |
| `DiagramBlock` | Renderiza o Mermaid; alterna entre diagrama e código; botão de copiar |
| `StatusLine` | “Buscando na documentação…”, “Lendo trechos…”, “Gerando resposta…” |

### 6. Telas de gestão (Admin e Suporte)

- [ ] **`ProjectsAdminView`** (`admin` e `suporte`):
  - Lista projetos (nome, slug, selo da origem `Local` ou `Nuvem S3/GCS`, nº de documentos `public`/`internal`, data da última indexação).
  - Formulário para criar/editar projeto (com atalho para `SettingsView` → aba Origem dos Documentos, visível para `admin`).
  - Lista de documentos do projeto com status de visibilidade (`public` / `internal`) e botão **Sincronizar e Reindexar** com acompanhamento de progresso.
  - Botão **Excluir / Arquivar projeto** exibido exclusivamente para `admin` (com modal de confirmação).
- [ ] **`UsersAdminView`** (`admin` e `suporte`):
  - Lista contas (para `suporte`, apenas contas `cliente`; para `admin`, todas as roles com filtro por role/projeto).
  - Criar/editar conta: nome, e-mail, senha inicial/redefinição, status ativo/inativo e **vínculo de projeto(s)** para contas `cliente`.
  - Seleção de role (`admin`, `suporte`, `cliente`) habilitada somente para `admin`.
- [ ] **`SettingsView`** (`admin` somente), organizada em **abas**:
  - **Aba 1 — Provedor de IA (Gemini):**
    - Exibe status atual (`Configurada via Banco` / `Fallback .env` / `Não configurada`), sufixo mascarado (`...x9K2`), modelo ativo, data e autor da última rotação.
    - Formulário de rotação: campo de nova chave (tipo `password`, nunca pré-preenchido), seleção/edição de `GEMINI_MODEL`, botão **Testar chave** (`POST /api/admin/settings/gemini/test`) e botão **Salvar e rotacionar** (`PUT /api/admin/settings/gemini`).
  - **Aba 2 — Origem dos Documentos (Local / Nuvem):**
    - Seletor de projeto + opção de tipo de origem: **Local** ou **Nuvem (`S3 / Compatível` ou `Google Cloud Storage`)**.
    - Quando **Local**: campo de caminho relativo dentro de `CORPUS_DIR` (ex.: `projeto-principal`).
    - Quando **Nuvem (S3/compatível)**: campos `bucket`, `prefix`, `region`, `endpoint_url` (opcional para MinIO/R2) e credenciais (`Access Key ID` e `Secret Access Key` em campos `password`, nunca pré-preenchidos após salvos — exibe apenas `credentials_hint` mascarado e status `Configurada`).
    - Quando **Nuvem (GCS)**: campos `bucket`, `prefix` e campo/upload do JSON da *service account* (nunca exibido após salvo; mostra apenas e-mail mascarado da conta).
    - Botão **Testar conexão** (`POST /api/projects/{slug}/source/test`) que valida acesso/listagem antes de gravar, e botão **Salvar origem** (`PUT /api/projects/{slug}/source`).
  - **Aba 3 — Auditoria (`audit_logs`):**
    - Tabela filtrável de ações administrativas recentes (rotações de chave Gemini, alterações de origem/credenciais de nuvem, usuários e projetos).

### 7. Renderização segura

O texto do modelo e dos documentos é **não confiável**.

- [ ] `markdown-it` com HTML bruto desabilitado e `DOMPurify` sobre o resultado.
- [ ] Links externos com `rel="noopener noreferrer"` e `target="_blank"`.
- [ ] `mermaid.initialize({ startOnLoad: false, securityLevel: "strict" })`; renderizar com `mermaid.render` e inserir o SVG resultante com sanitização.
- [ ] Se o Mermaid falhar ao interpretar o código, mostrar o código cru em bloco de código, sem quebrar a mensagem.

### 8. Experiência de streaming e feedback de estado

Mesmo com o Gemini respondendo rápido, manter feedback claro por fase melhora a percepção de velocidade e transparência:

- [ ] Mostrar as **fontes assim que o evento `sources` chegar**, antes do primeiro token.
- [ ] Indicador de progresso por fase (`StatusLine`) e contador discreto de tempo decorrido.
- [ ] Botão **Parar** sempre visível durante a geração.
- [ ] Exibir o provedor e o modelo usados na resposta (vem em `done.metrics`) — discreto para `cliente`, completo para `suporte`/`admin` (incluindo indicação quando houve abstenção rápida via *short-circuit*).
- [ ] Mensagem específica quando a resposta for a de abstenção: sugerir reformular a pergunta.

### 9. Feedback e acessibilidade

- [ ] Polegar para cima/baixo por resposta (`POST /api/feedback` com `query_id` e comentário opcional), alimentando a dashboard de analytics e o conjunto de avaliação.
- [ ] Foco no campo de entrada, navegação por teclado nas fontes, região `aria-live` para o status da geração.
- [ ] Tema claro/escuro seguindo o sistema.

### 10. Testes

- [ ] Parser de eventos SSE com *chunks* fragmentados (o evento pode chegar cortado no meio).
- [ ] Store de auth e guardas de rota: redirecionamento sem login, ocultação de menus e bloqueio de rotas por role (`cliente` vs `suporte` vs `admin`).
- [ ] Store do chat: fluxo normal (capturando `query_id`), troca de projeto, erro no meio, cancelamento.
- [ ] Renderização: HTML malicioso é neutralizado; marcadores `[n]` viram chips; marcador sem fonte correspondente não quebra.
- [ ] (Opcional) teste ponta a ponta com Playwright contra a API com LLM falso cobrindo login nos 3 perfis.

## Entregáveis

- Aplicação em `web/` com login, chat multi-projeto, fontes, diagramas e telas de gestão (`ProjectsAdminView`, `UsersAdminView`, `SettingsView`).
- Tipos gerados a partir do OpenAPI, scripts de verificação.

## Marco M7

- No navegador, o login funciona nos 3 perfis:
  - `cliente` acessa apenas seu projeto, recebe respostas focadas em fluxos/menus e não vê menus administrativos nem fontes `internal`;
  - `suporte` alterna entre projetos, vê fontes técnicas, gerencia projetos/clientes e consegue pré-visualizar no modo `cliente`;
  - `admin` gerencia todas as roles, consegue testar e rotacionar a chave de API do Gemini pela aba Provedor de IA e configurar/testar a origem dos documentos (Local ou Nuvem com credenciais criptografadas) pela aba Origem dos Documentos.
- Uma pergunta real mostra primeiro as fontes, depois a resposta em streaming, com citações clicáveis e diagramas Mermaid renderizados.
- **Parar** interrompe a resposta; feedback registra no banco.
- `npm run typecheck`, `lint` e `test` passam.

## Armadilhas

- **Confiar apenas em esconder botões no frontend:** ocultar a tela de Configurações para `suporte` é UX, não segurança; a proteção real deve sempre estar no backend (etapa 06b/07).
- **`v-html` sem sanitização** abre espaço para XSS por conteúdo de documento ou saída do modelo.
- **Renderizar markdown a cada token** deixa a interface travada; use *buffer* por quadro.
- **Mermaid pesado no pacote inicial:** carregue por `import()` dinâmico, só quando houver diagrama.
- **IDs de diagrama repetidos** em várias mensagens quebram a renderização; gere um id único por bloco.
- **Evento SSE cortado entre dois pedaços de rede:** o parser precisa acumular até encontrar a linha em branco que separa eventos.

## Próxima etapa

`08b-dashboard-analytics.md`
