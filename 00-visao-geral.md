# Plano de implementação: RAG sobre a documentação da aplicação

**Versão 2.1 · dezembro de 2026**

## Objetivo

Construir uma plataforma de perguntas e respostas (iniciando como PoC com um projeto e preparada para múltiplos projetos) sobre a documentação de aplicações web (arquivos `.docx`, `.pdf`, `.md` e diagramas Mermaid), com respostas ancoradas em fontes citáveis, controle de acesso por perfil (`admin`, `suporte`, `cliente`), prompts adaptados à audiência e dashboard de analytics sobre o uso.

Restrições que guiam todas as decisões:

- **Custo zero.** Nada de APIs pagas.
- **Foco no Gemini (free tier) para geração.** Em vez de depender de LLM lento em CPU, a geração principal usa o free tier do Gemini, com o Ollama local mantido apenas para **embeddings (`bge-m3`)** — rápidos em CPU e sem gastar cota da API — e como **contingência opcional** (modo offline ou cota esgotada).
- **Multi-projeto desde a base.** Começa populado com um projeto, mas o modelo de dados, ingestão, busca e interface já suportam adicionar novos projetos sem refatoração.

## Como usar este plano

Cada arquivo é uma etapa. Dentro de cada um você encontra: objetivo, passos com caixas de seleção, entregáveis, **marco** (critério de aceite) e armadilhas conhecidas. Não avance para a etapa seguinte sem cumprir o marco da atual.

## Decisões já tomadas

| Tema | Decisão |
|---|---|
| Backend | Python 3.12+, FastAPI |
| Tipagem | Pydantic + pyright em modo `strict` + ruff |
| Gerenciador de projeto | `uv` |
| Banco | PostgreSQL 17 + `pgvector` + busca textual nativa (`unaccent` + `pt_unaccent` com pesos `A/B` + `simple` peso `C` para termos técnicos) |
| Embeddings | `bge-m3` local via Ollama (1024 dimensões; preserva 100% da cota do Gemini para geração) |
| LLM | Interface única; **Gemini (free tier) como provedor padrão** e Ollama local como fallback opcional |
| Orquestração do RAG | Código próprio, sem LangChain/LlamaIndex, com abstenção rápida (*short-circuit*) antes do LLM |
| Frontend | Vue 3 + Vite + TypeScript + Pinia |
| Fonte canônica dos documentos | `.docx` convertido para markdown (PDF só para conferência; imagens extraídas disponíveis nas fontes) |
| Multi-projeto | Isolamento lógico por `project_id` em documentos, chunks, logs e consultas |
| Autenticação | Sessão server-side no Postgres + cookie `HttpOnly`/`SameSite=Lax` + senhas com **`bcrypt`** (`pwdlib[bcrypt]`) |
| Autorização (RBAC) | 3 roles: `admin`, `suporte` e `cliente` (com visibilidade `public`/`internal` por documento e por padrão de heading) |
| Prompts por perfil | Perfil `cliente` (fluxos e navegação em menus) e perfil `suporte` (detalhes técnicos: jobs, tabelas, endpoints) |
| Origem dos documentos | Configurável por projeto: **Local** (pasta) ou **Nuvem** (S3/compatível, GCS), com credenciais criptografadas em repouso (Fernet) |
| Chave de API do Gemini | Criptografia simétrica autenticada (**Fernet / AES-256-GCM**) em repouso no Postgres com rotação pela interface (`admin`) e fallback `.env` na CLI |
| Analytics | Telemetria em `query_logs` (incluindo embedding da pergunta e palavras-chave) alimentando dashboard com nuvem de palavras, segmentação semântica de perguntas e filtros |

## Perfis de acesso (RBAC)

| Capacidade | `admin` | `suporte` | `cliente` |
|---|:---:|:---:|:---:|
| Chat nos projetos autorizados | ✔ | ✔ | ✔ |
| Enxergar e alternar entre **todos** os projetos | ✔ | ✔ | ✘ (somente seu(s) projeto(s)) |
| Recuperar documentos/seções `internal` (técnicos) | ✔ | ✔ | ✘ (apenas `public`) |
| Perfil de prompt padrão | Técnico (`suporte`, com opção de pré-visualizar como `cliente`) | Técnico (`suporte`, com opção de pré-visualizar como `cliente`) | Negócio/Fluxos (`cliente`) |
| Criar/editar projetos e disparar reindexação | ✔ | ✔ | ✘ |
| Excluir ou arquivar projetos | ✔ | ✘ | ✘ |
| Criar e editar contas `cliente` (e vínculos de projeto) | ✔ | ✔ | ✘ |
| Criar/editar contas `suporte` e `admin`, alterar roles | ✔ | ✘ | ✘ |
| Rotacionar chave de API do Gemini, origem/credenciais de nuvem e configurações globais | ✔ | ✘ | ✘ |
| Acessar Dashboard de Analytics | ✔ | ✔ | ✘ |

## Arquitetura

```mermaid
flowchart LR
  subgraph Ingestao["Ingestão por projeto (offline / admin)"]
    D["Origem local ou nuvem (S3/GCS): docx, md, pdf, mermaid"] --> C["Sync, conversão, imagens e visibilidade (doc + headings)"]
    C --> K["Chunking por headings + título do doc"]
    K --> E["Embeddings bge-m3 (Ollama local)"]
    E --> P[("Postgres: projects, users, sessions, chunks, query_logs, app_secrets")]
  end
  subgraph Consulta["Consulta autenticada (online)"]
    U["Usuário (cookie HttpOnly)"] --> A["Auth + RBAC + escopo de projeto/visibilidade"]
    A --> QE["Embedding da pergunta"]
    QE --> H["Busca híbrida + RRF ponderado + Small-to-Big"]
    P --> H
    H --> SC{"Relevância mínima?"}
    SC -->|não| AB["Abstenção rápida (sem gastar cota)"]
    SC -->|sim| PR["Prompt por perfil (cliente / suporte)"]
    PR --> L{"LLM"}
    L -->|padrão| G["Gemini free tier (chave rotacionável)"]
    L -->|fallback opcional| O["Ollama local"]
    G --> R["Stream SSE + fontes/imagens + telemetria"]
    O --> R
    AB --> R
    R --> P
  end
  R --> V["Front Vue (Chat + Gestão + Analytics)"]
  P --> AN["Serviço de Analytics"]
  AN --> V
```

## Etapas e marcos

| # | Arquivo | Resultado | Marco |
|---|---|---|---|
| 01 | `01-ambiente-e-fundacoes.md` | Esqueleto do projeto, Postgres, Ollama (`bge-m3`), qualidade de código | **M0**: `rag doctor` todo verde |
| 02 | `02-ingestao-e-indexacao.md` | Corpus multi-projeto convertido, `unaccent`/`setweight`, visibilidade por doc/heading e imagens | **M1**: projeto inicial indexado, amostra inspecionada |
| 03 | `03-recuperacao-hibrida.md` | Busca híbrida com RRF ponderado por perfil, *cap* por doc, *Small-to-Big* e *short-circuit* | **M2**: `rag search` devolve trechos relevantes respeitando escopo |
| 04 | `04-diagnosticos-e-decisao.md` | Diagnóstico do corpus (incl. imagens sem alt-text), avaliação de recuperação e calibração do *short-circuit* | **M3**: relatório e portão G1 registrados |
| 05 | `05-geracao-local.md` | Núcleo de geração: interface `LLM`, prompts por perfil (`cliente`/`suporte`), `answer.py`, `rag ask` (+ fallback Ollama opcional) | **M4**: pipeline de prompt, citações e abstenção rápida validados |
| 06 | `06-plano-b-gemini.md` | Provedor **Gemini (padrão)**, limites, retentativas, cache, rotação de chave e avaliação de respostas | **M5**: respostas avaliadas nos dois perfis, G2/G3 registradas |
| 06b | `06b-autenticacao-roles-e-gestao.md` | Login por sessão `HttpOnly`, `bcrypt` para senhas, RBAC, gestão e Fernet para chave Gemini | **M5b**: auth, permissões e rotação de chave validados por testes |
| 07 | `07-api.md` | API FastAPI autenticada com SSE, mídia segura, gestão e telemetria (`query_logs`) | **M6**: `/api/chat` e rotas protegidas consumíveis via HTTP |
| 08 | `08-frontend-vue.md` | Login, chat multi-projeto com fontes/prints/diagramas e telas de gestão | **M7**: uso ponta a ponta no navegador para os 3 perfis |
| 08b | `08b-dashboard-analytics.md` | Dashboard com nuvem de palavras, segmentação semântica de perguntas e filtros | **M7b**: dashboard funcional com filtros combinados e exportação |
| 09 | `09-refinamentos-e-entrega.md` | Melhorias guiadas por métricas, empacotamento, aceite da PoC | **M8**: PoC aceita |

## Ordem e dependências

```mermaid
flowchart LR
  E01["01 Ambiente"] --> E02["02 Ingestão"] --> E03["03 Recuperação"] --> E04["04 Diagnósticos"]
  E04 --> E05["05 Núcleo de Geração"] --> E06["06 Gemini (Padrão)"] --> E06B["06b Auth e Gestão"]
  E06B --> E07["07 API"] --> E08["08 Front Vue"] --> E08B["08b Analytics"] --> E09["09 Refinamentos"]
```

## Portões de decisão

| Portão | Onde | Pergunta | Se a resposta for não |
|---|---|---|---|
| **G1** | Etapa 04 | A recuperação encontra o trecho certo com frequência suficiente (Recall@5 ≥ 80%, 0% vazamento `internal`) e o limiar de *short-circuit* está calibrado? | Voltar à 02/03 e ajustar chunking, parser de Mermaid, pesos do RRF ou expansão. Não mexer no LLM ainda. |
| **G2** | Etapa 06 | O modelo Gemini (free tier) atende na rubrica de qualidade (nos perfis `cliente` e `suporte`) e nos limites de cota? | Ajustar prompt, orçamento de contexto, trocar modelo do free tier ou habilitar fallback local opcional (etapa 05). |
| **G3** | Etapa 06 | Confirmar `gemini` como padrão e decidir se o fallback `auto` (com Ollama local) fica habilitado para contingência offline. | Registrar a decisão em ADR-004. |

## Variáveis de ambiente (`.env`)

| Variável | Exemplo | Uso |
|---|---|---|
| `DATABASE_URL` | `postgresql://rag:rag@127.0.0.1:5432/rag` | Conexão com o Postgres |
| `OLLAMA_URL` | `http://127.0.0.1:11434` | Servidor Ollama (embeddings `bge-m3` e fallback LLM opcional) |
| `EMBED_MODEL` | `bge-m3` | Modelo de embeddings |
| `LLM_PROVIDER` | `gemini` (padrão) / `auto` / `ollama` | Provedor de geração |
| `GEMINI_API_KEY` | (segredo, opcional) | Fallback da chave do AI Studio (usado se não houver chave ativa no banco) |
| `GEMINI_MODEL` | definido na etapa 06 | Modelo Gemini padrão |
| `OLLAMA_LLM_MODEL` | (opcional) | LLM local apenas se habilitar fallback offline |
| `APP_SECRET_KEY` | chave Fernet (32 bytes base64) | Criptografia simétrica autenticada da chave Gemini e segredos no Postgres |
| `SESSION_TTL_HOURS` | `24` | Tempo de vida padrão da sessão de login |
| `COOKIE_SECURE` | `false` (dev) / `true` (prod) | Define atributo `Secure` do cookie de sessão |
| `CORPUS_DIR` | `./corpus` | Diretório raiz dos projetos (`corpus/<slug>/`) |
| `DEFAULT_PROJECT` | `projeto-principal` | Projeto padrão usado em comandos CLI quando `--project` é omitido |
| `CANDIDATES` | `20` | Candidatos por ramo da busca híbrida |
| `TOP_K` | `5` | Trechos enviados ao LLM |
| `MAX_CHUNKS_PER_DOC` | `3` | Limite de trechos do mesmo documento no `TOP_K` |
| `MIN_COSINE_SIM` | `0.35` (calibrar na etapa 04) | Limiar de abstenção rápida (*short-circuit*) sem chamada ao LLM |

## Estimativa de esforço

Valores grosseiros, em sessões de trabalho de 2 a 3 horas. Servem para planejar, não para prometer prazo.

| Etapa | Sessões |
|---|---|
| 01 | 1 |
| 02 | 2 a 4 |
| 03 | 1 a 2 |
| 04 | 2 |
| 05 | 1 a 2 |
| 06 | 1 a 2 |
| 06b | 2 a 3 |
| 07 | 2 |
| 08 | 4 a 6 |
| 08b | 2 a 4 |
| 09 | aberta |

## Registro de decisões

Mantenha uma nota curta por decisão relevante em `docs/decisoes/ADR-NNN-titulo.md` (contexto, opções, decisão, consequências). As etapas 04, 06 e 06b indicam quando registrar.
