# Etapa 03: Recuperação híbrida

**Objetivo:** dada uma pergunta dentro de um projeto e perfil de acesso, devolver os trechos mais relevantes combinando busca semântica (vetores) e busca por palavras-chave (texto sem acentos + pesos por seção + termos técnicos), tudo no Postgres, com diversidade por documento, expansão de contexto (*Small-to-Big*) e detecção precoce de falta de relevância (*short-circuit*). Ainda **sem LLM**: a qualidade da recuperação é medida isoladamente.

**Duração estimada:** 1 a 2 sessões.

## Por que híbrida com pesos e `unaccent`

- A busca vetorial entende paráfrases (“como cadastro um cliente?” encontra “criação de clientes”).
- A busca textual (`pt_unaccent` + `simple` com pesos `A/B/C`) acerta nomes de telas, endpoints, nomes de tabelas/jobs, siglas e códigos de erro — mesmo quando o usuário digita sem acentos.
- A fusão por **RRF ponderado (Weighted Reciprocal Rank Fusion)** permite equilibrar os dois ramos conforme o perfil: perguntas de `cliente` (linguagem natural) tendem a se beneficiar de maior peso semântico (`w_sem`), enquanto perguntas de `suporte` (nomes de jobs, tabelas e erros) se beneficiam de maior peso lexical (`w_lex`).

## Isolamento obrigatório na busca

Toda consulta em `store.py` exige obrigatoriamente:

1. **`project_id`** (nunca buscar chunks de outro projeto acidentalmente).
2. **`allowed_visibilities`**:
   - Para `cliente` (ou pré-visualização como cliente): `('public',)` — documentos e seções marcados como `internal` são **invisíveis** na busca.
   - Para `suporte` e `admin`: `('public', 'internal')`.

## Passos

### 1. Funções de busca em `store.py`

- [ ] Definir dataclass `SearchFilters(project_id: int, allowed_visibilities: tuple[str, ...], source_types: list[str] | None = None, doc_keys: list[str] | None = None)`.
- [ ] `search_vector(qvec, n, filters)`: ordena por distância de cosseno (`embedding <=> :qvec`), sempre filtrando `project_id` e `visibility = ANY(...)`.
- [ ] `search_lexical(q, n, filters)`: ordena por `ts_rank_cd(tsv, query, 32)` usando `pt_unaccent`, sempre filtrando `project_id` e `visibility = ANY(...)`.
- [ ] `search_hybrid(q, qvec, n, k, top, filters, w_sem, w_lex, max_per_doc)`: consulta híbrida abaixo + controle de diversidade por documento.
- [ ] Registrar o tipo `vector` na conexão (`pgvector.psycopg.register_vector`, configurado no pool).

### 2. Consulta híbrida com RRF ponderado e similaridade real

```sql
WITH sem AS (
  SELECT id,
         1 - (embedding <=> %(qvec)s) AS cosine_sim,
         ROW_NUMBER() OVER (ORDER BY embedding <=> %(qvec)s) AS rnk
  FROM chunks
  WHERE project_id = %(project_id)s
    AND visibility = ANY(%(visibilities)s)
    -- filtros opcionais: AND source_type = ANY(%(source_types)s)
  ORDER BY embedding <=> %(qvec)s
  LIMIT %(n)s
),
lex AS (
  SELECT c.id,
         ts_rank_cd(c.tsv, q.query, 32) AS lex_rank,
         ROW_NUMBER() OVER (ORDER BY ts_rank_cd(c.tsv, q.query, 32) DESC) AS rnk
  FROM chunks c,
       LATERAL (
         SELECT replace(websearch_to_tsquery('pt_unaccent', %(q)s)::text, '&', '|')::tsquery AS query
       ) q
  WHERE c.project_id = %(project_id)s
    AND c.visibility = ANY(%(visibilities)s)
    -- filtros opcionais: AND c.source_type = ANY(%(source_types)s)
    AND q.query <> ''::tsquery
    AND c.tsv @@ q.query
  ORDER BY ts_rank_cd(c.tsv, q.query, 32) DESC
  LIMIT %(n)s
)
SELECT c.id, c.project_id, c.document_id, d.doc_key, c.doc_title, c.ordinal,
       c.heading_path, c.source_type, c.visibility, c.content, c.metadata,
       COALESCE(%(w_sem)s / (%(k)s + sem.rnk), 0) + COALESCE(%(w_lex)s / (%(k)s + lex.rnk), 0) AS score,
       COALESCE(sem.cosine_sim, 1 - (c.embedding <=> %(qvec)s)) AS cosine_sim,
       sem.rnk AS rank_vector,
       lex.rnk AS rank_lexical,
       lex.lex_rank AS lexical_score
FROM chunks c
JOIN documents d ON d.id = c.document_id
LEFT JOIN sem ON sem.id = c.id
LEFT JOIN lex ON lex.id = c.id
WHERE sem.id IS NOT NULL OR lex.id IS NOT NULL
ORDER BY score DESC
LIMIT %(candidate_pool)s;
```

Observações:

- `ts_rank_cd(c.tsv, q.query, 32)` normaliza o score pelo comprimento do trecho (flag `32` = `rank / (rank + 1)`), evitando que chunks muito longos dominem o ramo lexical.
- A guarda `q.query <> ''::tsquery` evita erro ou varredura inútil quando a pergunta só contém stopwords.
- O `replace('&', '|')` troca o **E** implícito do `websearch_to_tsquery` por **OU**, evitando que perguntas longas zerem o ramo lexical.
- Retornar `cosine_sim` real é essencial para a **abstenção rápida (*short-circuit*)** (passo 5), já que o score do RRF perde a noção de relevância absoluta.
- Filtros de escopo (`project_id`, `visibility`) e filtros opcionais (`source_type`, documento) **devem** entrar no `WHERE` de **ambos** os ramos (`sem` e `lex`), antes do `LIMIT %(n)s`.

### 3. Diversidade por documento (*cap*) e expansão *Small-to-Big*

- [ ] **Limite de chunks por documento (`MAX_CHUNKS_PER_DOC`, padrão 3):** buscar `candidate_pool = top * 3` na query acima e filtrar em Python mantendo no máximo `MAX_CHUNKS_PER_DOC` chunks do mesmo `document_id` no `TOP_K`. Isso evita que um manual longo ocupe todos os 5 slots e esconda um diagrama Mermaid ou documento complementar.
- [ ] **Expansão *Small-to-Big* (vizinhança da seção):** para os melhores resultados (ex.: top 1 ou top 2), buscar opcionalmente o chunk anterior e/ou seguinte do mesmo documento e mesma seção (`ordinal ± 1`, com **mesmo `project_id`, `visibility` e `heading_path`**) quando houver folga no orçamento de tokens. Isso evita cortar um passo a passo de menu ao meio para o perfil `cliente`.
- [ ] Testar ambos os parâmetros de forma controlada na etapa 04.

### 4. Parâmetros configuráveis

| Parâmetro | Padrão inicial | Observação |
|---|---|---|
| `CANDIDATES` (`n`) | 20 | Candidatos por ramo |
| `RRF_K` (`k`) | 60 | Valor clássico; testar 30 e 100 na etapa 04 |
| `TOP_K` (`top`) | 5 | Trechos enviados ao LLM |
| `MAX_CHUNKS_PER_DOC` | 3 | Evita monopólio de um único documento no `TOP_K` |
| Pesos RRF (`cliente`) | `w_sem = 1.2`, `w_lex = 0.8` | Privilegia paráfrases em linguagem natural (calibrar na etapa 04) |
| Pesos RRF (`suporte`) | `w_sem = 1.0`, `w_lex = 1.2` | Privilegia nomes exatos de jobs, tabelas e códigos (calibrar na etapa 04) |
| `MIN_COSINE_SIM` | `0.35` (calibrar na etapa 04) | Limiar do *short-circuit* de abstenção rápida |

### 5. Abstenção rápida (*short-circuit*) antes do LLM

Para poupar cota do Gemini free tier e evitar que o LLM alucine sobre trechos irrelevantes:

- [ ] Criar função `should_short_circuit(results, min_cosine_sim, min_lexical_score) -> bool`:
  - retorna `True` (abster imediatamente sem chamar o LLM) se a lista estiver vazia **ou** se `max(r.cosine_sim) < min_cosine_sim` **e** nenhum resultado tiver match lexical relevante (`rank_lexical` ausente ou `lexical_score < min_lexical_score`).
- [ ] O limiar exato é calibrado na etapa 04 com o conjunto de perguntas `sem_resposta` (garantindo que nenhuma pergunta válida seja descartada por engano).

### 6. Comando `rag search`

```bash
rag search "como funciona a validacao do cadastro?" \
  --project projeto-principal \
  --profile cliente \
  --mode hybrid --k 5 --explain
```

- [ ] `--project <slug>` (usa `DEFAULT_PROJECT` se omitido).
- [ ] `--profile cliente|suporte` (define `allowed_visibilities` e pesos `w_sem`/`w_lex`).
- [ ] `--mode vector|lexical|hybrid`.
- [ ] `--explain` mostra, por resultado: score RRF, `cosine_sim`, posição em cada ramo, `visibility`, `doc_title`, `heading_path`, trecho e indica se o *short-circuit* de abstenção dispararia.
- [ ] Imprime o tempo de embedding da pergunta e o tempo da consulta SQL separadamente.

### 7. Variações opcionais (só se o diagnóstico pedir)

- [ ] Extensão `pg_trgm` para tolerar erros de digitação severos em nomes de telas ou tabelas.
- [ ] Índice HNSW em `embedding`, quando a busca exata ficar lenta (atenção: com índice HNSW e filtros por `project_id`, usar `hnsw.iterative_scan = relaxed_order` do pgvector 0.8+ ou índice parcial por projeto grande).

## Entregáveis

- `store.py` com as três buscas, RRF ponderado, *cap* por documento, expansão *Small-to-Big* e `should_short_circuit`.
- Comando `rag search` com `--project`, `--profile` e `--explain`.
- Testes:
  - busca devolve o chunk esperado para perguntas com e sem acento e com identificadores técnicos (`snake_case`);
  - isolamento multi-projeto: busca no projeto A **nunca** retorna chunks do projeto B;
  - isolamento de visibilidade: busca com `--profile cliente` **nunca** retorna chunks `internal` (inclusive durante a expansão *Small-to-Big*);
  - diversidade: nenhum documento ultrapassa `MAX_CHUNKS_PER_DOC` quando há outros documentos candidatos.

## Marco M2

- Para 10 perguntas formuladas à mão (incluindo consultas sem acento e nomes técnicos), o trecho certo aparece entre os 5 primeiros em boa parte dos casos, e você consegue explicar, olhando o `--explain`, por que os erros aconteceram.
- Testes automatizados de isolamento por `project_id` e `visibility` passam.
- Tempo total sem LLM (embedding da pergunta + SQL) em ordem de poucos segundos no máximo. Registre os valores medidos.

## Armadilhas

- **Ramo textual vazio:** quase sempre é o E implícito ou falta de `unaccent`. Confira se `pt_unaccent` e o `replace` estão aplicados.
- **Filtrar `project_id` ou `visibility` só no `SELECT` externo:** erro grave. O filtro precisa estar dentro das CTEs `sem` e `lex`, antes do `LIMIT %(n)s`.
- **Limiar de *short-circuit* agressivo demais:** se `MIN_COSINE_SIM` for alto demais, perguntas válidas com vocabulário diferente serão recusadas antes de chegar ao LLM. Calibre de forma conservadora na etapa 04.
- **Scores do RRF são pequenos** (por volta de 0,01 a 0,03). Use `cosine_sim` (e não o score RRF) para calibrar o *short-circuit*.

## Próxima etapa

`04-diagnosticos-e-decisao.md`
