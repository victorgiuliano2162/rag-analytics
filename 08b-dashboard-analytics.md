# Etapa 08b: Dashboard de Analytics

**Objetivo:** transformar os dados registrados em `query_logs` (etapa 07) em uma dashboard analítica para `admin` e `suporte`, com nuvem de palavras interativa, segmentação das principais perguntas realizadas pelos usuários, identificação de lacunas na documentação e filtros combinados (temporais, por projeto, por role, status, feedback e provedor).

**Duração estimada:** 2 a 4 sessões.

## Quem acessa

- **`admin` e `suporte`:** acesso completo a todos os projetos e filtros.
- **`cliente`:** acesso negado (HTTP 403 no backend; menu oculto no frontend).

## Filtros globais suportados

Todos os endpoints de analytics compartilham o mesmo objeto de filtro (`AnalyticsFilters`), refletido na query string da URL para permitir compartilhar recortes específicos:

| Filtro | Parâmetro | Opções / Formato | Utilidade |
|---|---|---|---|
| **Período temporal** | `from`, `to` (presets `7d`, `30d`, `90d`, `all`) | ISO 8601 | Acompanhar tendências, picos pós-release e sazonalidade |
| **Granularidade** | `granularity` | `day` \| `week` \| `month` | Ajustar agrupamento da série temporal |
| **Projeto** | `project_ids` | Lista de IDs/slugs ou todos | Comparar projetos ou isolar um produto específico |
| **Role do usuário** | `roles` | `cliente`, `suporte`, `admin` | Separar dúvidas de clientes finais das dúvidas técnicas do suporte |
| **Perfil de prompt** | `prompt_profiles` | `cliente`, `suporte` | Distinguir consultas reais de testes de pré-visualização |
| **Status da resposta** | `status` | `answered` \| `abstained` \| `error` | Isolar lacunas de documentação (`abstained`) ou falhas operacionais |
| **Feedback** | `feedback` | `positive` \| `negative` \| `none` | Priorizar respostas mal avaliadas |
| **Provedor / Modelo** | `provider` | `gemini` \| `ollama` \| `short_circuit` | Comparar latência, qualidade e economia de cota via abstenção rápida |
| **Termo / Palavra** | `term` | Texto livre ou clique na nuvem | Fazer *drill-down* em todas as perguntas com aquele termo |

## Passos

### 1. Extração de palavras-chave para a nuvem (`analytics/keywords.py`)

Usar diretamente o `tsvector` do Postgres na nuvem exibe radicais truncados (`cadastr`, `faturament`). Para uma nuvem legível em português:

- [ ] Criar `extract_keywords(question: str) -> list[str]` (chamada ao gravar `query_logs` na etapa 07 e reutilizável em backfill):
  - converte para minúsculas e remove pontuação mantendo termos técnicos com hífen/underscore ou siglas (ex.: `nfe`, `api`, `cnab`, `cpf`);
  - remove stopwords em português + stopwords conversacionais de chat (`como`, `fazer`, `posso`, `qual`, `quais`, `onde`, `quando`, `sistema`, `aplicacao`, `funciona`);
  - descarta tokens com menos de 3 caracteres (exceto allowlist de siglas técnicas configurável);
  - remove duplicatas dentro da mesma pergunta (para que uma pergunta longa repetindo uma palavra não distorça o peso).
- [ ] Agregação SQL da nuvem de palavras:

```sql
SELECT kw AS term,
       COUNT(*) AS frequency,
       COUNT(*) FILTER (WHERE abstained) AS abstained_count,
       COUNT(*) FILTER (WHERE feedback = -1) AS negative_count
FROM query_logs,
     LATERAL unnest(keywords) AS kw
WHERE created_at >= %(from_dt)s
  AND created_at <= %(to_dt)s
  -- demais filtros (project_id, user_role, status, feedback, provider)
GROUP BY kw
ORDER BY frequency DESC
LIMIT %(limit)s;
```

- [ ] Retornar `frequency`, `abstained_count` e `negative_count` por termo para que o frontend possa dimensionar a palavra pela frequência e destacar visualmente termos com alta taxa de abstenção ou feedback negativo.

### 2. Segmentação das principais perguntas (`analytics/clustering.py`)

Agrupar perguntas apenas por texto exato falha porque usuários perguntam a mesma coisa de formas diferentes (“como emitir 2ª via do boleto?” vs “onde gero segunda via de cobrança?”). Como `query_logs.question_embedding` já guarda o vetor `bge-m3` de cada pergunta:

- [ ] Implementar agrupamento semântico leve em CPU (`segment_questions(rows, similarity_threshold=0.82)`):
  - lê `(id, question, question_embedding, project_id, user_role, abstained, feedback, created_at)` das perguntas filtradas (limitado às N mais recentes, ex.: 2000, para manter resposta sub-segundo);
  - executa agrupamento incremental por centróide (similaridade de cosseno ≥ `0.82`): se a pergunta for próxima de um grupo existente, entra nele e atualiza o centróide; senão, cria um novo grupo;
  - seleciona como **pergunta representativa** do segmento a pergunta real mais próxima do centróide;
  - ordena os segmentos por volume (`count DESC`), com modos de ordenação alternativos: *mais frequentes*, *maior abstenção (lacunas)* e *maior feedback negativo*.
- [ ] Cada segmento devolve:
  - `cluster_id`, `representative_question`, `count`, `share_pct`;
  - `abstention_rate`, `negative_feedback_rate`, `positive_feedback_rate`;
  - `top_projects`, `role_breakdown` (`{cliente: N, suporte: M, admin: K}`);
  - `sample_questions` (top 5 exemplos reais com `query_id`, data, projeto e status).
- [ ] Cache curto em memória (ex.: TTL de 60 segundos por hash dos filtros) para evitar recalcular o clustering a cada troca de aba.

### 3. Consultas agregadas e KPIs (`analytics/queries.py`)

- [ ] **Visão geral (`overview`):**
  - total de perguntas, usuários únicos, taxa de abstenção (%), taxa de aprovação entre respostas avaliadas (%), total de feedbacks positivos/negativos, taxa de erro (%), TTFT mediano (`percentile_cont(0.5)`) e tempo total mediano.
  - quebras resumidas por **projeto**, por **role** e por **provedor** (`ollama` vs `gemini`).
- [ ] **Série temporal (`timeseries`):**
  - `date_trunc(%(granularity)s, created_at)` com volume total, abstenções, erros e latência mediana por período.
- [ ] **Documentos e seções mais consultados (`top-documents`):**
  - `unnest(cited_doc_ids)` cruzado com `documents` e `projects`, mostrando quais documentos concentram mais dúvidas (e se são `public` ou `internal`).
- [ ] **Drill-down de perguntas (`queries`):**
  - lista paginada das perguntas filtradas (incluindo filtro por `term` clicado na nuvem de palavras ou por `cluster_id`), com pergunta, projeto, role, perfil, fontes citadas, status, feedback, provedor e latência.
- [ ] **Exportação para avaliação (`export-eval`):**
  - exporta as perguntas do filtro atual (ex.: `status=abstained` ou `feedback=negative` de um projeto) em YAML já no formato de `eval/<project-slug>/questions.yaml`, agilizando o ciclo de melhoria contínua da etapa 09.

### 4. Endpoints da API (`src/rag/api/analytics.py`)

Todos exigem `require_roles("admin", "suporte")`:

| Método e rota | Função |
|---|---|
| `GET /api/analytics/overview` | KPIs principais e distribuições (projeto, role, provedor) |
| `GET /api/analytics/wordcloud` | Top termos (padrão 60) com frequência, abstenções e feedback negativo |
| `GET /api/analytics/question-segments` | Principais perguntas agrupadas semanticamente (`sort=volume\|abstention\|negative`) |
| `GET /api/analytics/timeseries` | Evolução temporal de volume, abstenção e latência |
| `GET /api/analytics/top-documents` | Documentos mais citados no período/filtro |
| `GET /api/analytics/queries` | Lista paginada de perguntas para inspeção (*drill-down*) |
| `GET /api/analytics/export-eval` | Download em YAML das perguntas filtradas para revisão e inclusão no `questions.yaml` |

### 5. Frontend da Dashboard (`web/src/views/AnalyticsView.vue`)

Carregar biblioteca de gráficos (ex.: `echarts` + `echarts-wordcloud`, ou `chart.js` + componente SVG de nuvem) via `import()` dinâmico para não pesar no carregamento inicial do chat:

| Componente | Responsabilidade |
|---|---|
| `AnalyticsFilterBar` | Presets de data (`7d`, `30d`, `90d`) + seletor de intervalo customizado, multi-select de projetos, role, status, feedback, provedor, campo de termo e botão “Limpar filtros” |
| `KpiCards` | Total de perguntas, % abstenção, % feedback positivo, latência mediana (TTFT/total) e usuários ativos |
| `WordCloudCard` | Nuvem de palavras interativa; clicar em uma palavra aplica o filtro `term` em toda a dashboard; tooltip mostra frequência e nº de abstenções; alternador opcional “Colorir por taxa de abstenção” |
| `QuestionSegmentsPanel` | Abas **Mais frequentes**, **Lacunas (sem resposta)** e **Feedback negativo**; cada grupo mostra pergunta representativa, volume, barras de role/projeto e expande para listar as perguntas reais |
| `TimeSeriesChart` | Gráfico de linha/barra (volume + abstenções + latência mediana) com seletor dia/semana/mês |
| `BreakdownCharts` | Distribuição por projeto, por role (`cliente` vs `suporte` vs `admin`), por provedor e ranking de documentos mais citados |
| `QueriesTableDrawer` | Tabela paginada de perguntas (acionada pelo *drill-down* ou ao final da página) + botão **Exportar para avaliação (YAML)** |

### 6. Privacidade e governança dos dados na dashboard

- [ ] Não expor e-mail ou nome de usuários finais na exportação YAML de avaliação (exportar apenas pergunta, perfil, projeto e data).
- [ ] Documentar política de retenção de `query_logs` (ex.: 180 ou 365 dias, ou anonimização de `user_id` após X meses).
- [ ] Garantir que perguntas sem resposta ou com erro também aparecem na nuvem e nos segmentos (é onde estão os insights mais valiosos sobre documentação faltante).

### 7. Testes

- [ ] `extract_keywords`: remove stopwords corretamente, preserva siglas técnicas, lida com acentos e pontuação.
- [ ] `segment_questions`: agrupa duas perguntas parafraseadas com embeddings próximos no mesmo cluster e mantém perguntas de temas distintos em clusters separados.
- [ ] Endpoints `/api/analytics/*`:
  - retornam HTTP 403 para usuário `cliente`;
  - respeitam combinação de filtros (intervalo de data + projeto + role + status + termo);
  - retornam payload vazio válido (sem erro 500) quando não há dados no período filtrado.
- [ ] Frontend: sincronização de filtros com a URL e clique na nuvem de palavras atualizando os demais painéis.

## Entregáveis

- Módulo `src/rag/analytics/` (`keywords.py`, `clustering.py`, `queries.py`) e roteador `/api/analytics/*`.
- `AnalyticsView.vue` e componentes de visualização/filtros carregados sob demanda.
- Testes de unidade e integração de analytics.

## Marco M7b

- `admin` e `suporte` acessam `/analytics` com dados reais populados pelo uso do chat; `cliente` é bloqueado (403).
- A nuvem de palavras renderiza termos legíveis em português e clicar em uma palavra filtra os demais gráficos e a lista de perguntas.
- A segmentação agrupa perguntas equivalentes e destaca lacunas (`abstained`) e feedbacks negativos.
- Todos os filtros (período, projeto, role, status, feedback, provedor e termo) funcionam combinados, e a exportação YAML gera um arquivo válido para avaliação.

## Armadilhas

- **Nuvem poluída por palavras genéricas (“como”, “fazer”, “erro”, “sistema”):** mantenha a lista de stopwords de domínio configurável e revisável conforme o uso real.
- **Radicais cortados do Postgres na nuvem:** evite usar os lexemas brutos do `tsvector` direto na UI; use `keywords text[]` normalizadas.
- **Clustering lento se o histórico crescer muito:** limite o agrupamento em tempo real às N perguntas mais recentes do filtro (ou mova para uma tabela materializada/job noturno na etapa 09 quando passar de dezenas de milhares de consultas).
- **Fuso horário nos filtros temporais:** armazene sempre `timestamptz` em UTC no Postgres e converta os limites `from`/`to` considerando o fuso do navegador/aplicação (ex.: `America/Sao_Paulo`), para que “Hoje” e “Últimos 7 dias” batam com o relógio do usuário.
- **Estado vazio:** projetos recém-criados ou filtros muito restritos retornam 0 linhas — garanta que `percentile_cont`, divisões de taxa e a nuvem de palavras tratem zero sem `NaN` ou erro de renderização.

## Próxima etapa

`09-refinamentos-e-entrega.md`
