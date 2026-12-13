# Etapa 02: Ingestão e indexação

**Objetivo:** transformar os documentos de origem de cada projeto em *chunks* pesquisáveis (texto, vetor, visibilidade, imagens associadas e metadados) no Postgres. É a etapa que mais influencia a qualidade final do RAG.

**Duração estimada:** 2 a 4 sessões.

## Organização multi-projeto e visibilidade

Mesmo começando com um único projeto, a ingestão já nasce separada por projeto (`slug`) e com classificação de **visibilidade** em dois níveis:

- **Diretório ou origem por projeto:** cada projeto pode ler documentos de uma **pasta local** (`corpus/<project-slug>/`, padrão inicial) ou de um **bucket em nuvem** (S3/compatível como AWS S3, MinIO, R2 ou Google Cloud Storage), configurado na aba de Configurações (etapas 06b/08). Em ambos os casos, a estrutura lógica esperada tem `manifest.yaml` e subpastas `docx/`, `md/`, `mermaid/`, `pdf/`.
- **Visibilidade (`public` vs `internal`):**
  - `public` (padrão): visível para `cliente`, `suporte` e `admin` (ex.: manuais de uso, guias de telas, fluxos de negócio).
  - `internal`: visível apenas para `suporte` e `admin` (ex.: documentação técnica de jobs, esquemas de tabelas do banco, arquitetura interna, runbooks). Documentos e seções `internal` **nunca** entram na busca nem nas citações de um usuário `cliente`.
  - **Separação dentro do mesmo `.docx`:** além de marcar documentos inteiros como `internal`, o `manifest.yaml` aceita `internal_heading_patterns` (regexes de títulos como *“Detalhes Técnicos”*, *“Tabelas do Banco”*, *“Jobs”*). Qualquer seção (e suas subseções filhas) cujo heading casar com um padrão recebe automaticamente `visibility = 'internal'`.

## Fontes e prioridade

Se o mesmo conteúdo existir em mais de um formato dentro do mesmo projeto, indexe **uma** versão só:

1. `.docx` convertido para markdown (fonte canônica).
2. `.md` original (quando não houver docx equivalente).
3. `.pdf` (somente conferência; só indexe se não houver docx nem md).
4. Mermaid (`.mmd`, `.mermaid` ou blocos ` ```mermaid ` dentro de markdown) é indexado à parte, como descrito no passo 4.

## Passos

### 1. Inventário, projetos e decisão de duplicatas

- [ ] Criar a pasta do primeiro projeto em `corpus/<project-slug>/` com subpastas `docx/`, `md/`, `mermaid/`, `pdf/`.
- [ ] Comando `rag inventory --project <slug>`: lista arquivo, tipo, tamanho, visibilidade efetiva e hash; sinaliza candidatos a duplicata (mesmo nome-base com extensões diferentes).
- [ ] Registrar decisões, títulos legíveis e regras de visibilidade em `corpus/<project-slug>/manifest.yaml`:

```yaml
project:
  slug: projeto-principal
  name: "Aplicação Principal"
  description: "Documentação funcional e técnica da aplicação"
  default_visibility: public   # public | internal
  internal_heading_patterns:   # seções dentro de docs public marcadas automaticamente como internal
    - "(?i)detalhes t[eé]cnicos"
    - "(?i)tabelas? do banco"
    - "(?i)jobs?\\b"
    - "(?i)arquitetura interna"
    - "(?i)endpoints? internos?"

documents:
  - id: cadastro-cliente
    title: "Cadastro de Cliente"
    canonical: docx/cadastro-cliente.docx
    visibility: public
    ignore: [pdf/cadastro-cliente.pdf, md/cadastro-cliente.md]
  - id: fluxo-pagamento
    title: "Fluxo de Pagamento"
    canonical: mermaid/fluxo-pagamento.mmd
    visibility: public
  - id: jobs-e-tabelas-faturamento
    title: "Jobs e Tabelas de Faturamento"
    canonical: md/jobs-e-tabelas-faturamento.md
    visibility: internal       # documento inteiro invisível para a role cliente
```

- [ ] Documentos não listados no manifesto entram com a prioridade padrão acima, `default_visibility` do projeto e `title` derivado do primeiro H1 ou do nome do arquivo.
- [ ] Ao rodar `rag ingest --project <slug>`, garantir que o registro do projeto existe na tabela `projects` (criando-o a partir do `manifest.yaml` se ainda não existir).

### 1b. Abstração de origem dos arquivos (`ingest/sources.py`)

Para que o pipeline de conversão, chunking e embeddings funcione de forma idêntica com arquivos locais ou em nuvem:

- [ ] Definir protocolo `CorpusSource` com método `sync(dest_dir: Path) -> Path`:
  - **`LocalSource`:** valida que o caminho configurado está dentro da raiz permitida (`CORPUS_DIR`, evitando *path traversal*) e aponta diretamente para a pasta local.
  - **`S3Source`** (AWS S3, MinIO, Cloudflare R2 — dependência opcional `boto3`): lê credenciais descriptografadas de `app_secrets`, lista objetos sob `bucket`/`prefix` e sincroniza apenas arquivos novos ou alterados (por `ETag`/tamanho) para `build/<slug>/source_cache/`.
  - **`GCSSource`** (Google Cloud Storage — dependência opcional `google-cloud-storage`): usa o JSON de *service account* descriptografado de `app_secrets` (sempre com permissão *read-only* no bucket) e sincroniza para `build/<slug>/source_cache/`.
- [ ] Ao rodar `rag ingest --project <slug>` (ou reindexação pela API), o pipeline chama `source.sync(...)` primeiro e depois executa exatamente os mesmos passos 2 a 7 sobre o diretório sincronizado.
- [ ] Adicionar método `test_connection() -> tuple[bool, str]` em cada fonte (valida existência da pasta local ou listagem de 1 objeto no bucket), usado pelo botão **Testar conexão** nas Configurações (etapa 08).

### 2. Conversão de docx para markdown e extração de imagens

- [ ] Comando base (por arquivo):

```bash
pandoc entrada.docx -f docx -t gfm --wrap=none --extract-media=build/<slug>/media/<id> -o build/<slug>/md/<id>.md
```

- [ ] Pós-processamento:
  - remover sumário/índice automático e cabeçalhos/rodapés repetidos;
  - capturar todas as referências de imagens extraídas (caminho relativo em `build/<slug>/media/<id>/...` e texto alternativo) para gravar em `chunks.metadata.images` e sinalizar `missing_alt: true` quando não houver texto alternativo (medido no diagnóstico da etapa 04);
  - no texto do chunk, substituir a sintaxe de imagem por um marcador limpo (`[imagem: <alt>]` quando houver alt-text, ou `[imagem da tela]` quando vazio);
  - normalizar níveis de heading (não pular de `#` para `###`);
  - manter a numeração das seções no título (ex.: `3.2 Regras de validação`), que ajuda a citar.
- [ ] O markdown e a mídia gerados são **derivados**: ficam em `build/<slug>/` e podem ser refeitos a qualquer momento.
- [ ] Tabelas muito complexas podem sair como HTML. Anote os casos e trate-os no chunker (passo 3).

### 3. Chunking por headings (com contexto do documento e regras de visibilidade)

Regras do `chunk.py`:

- [ ] Percorrer o markdown (com `markdown-it-py`) mantendo uma pilha de headings. Cada chunk guarda `doc_title` e `heading_path` (ex.: `Cadastro > Regras de validação`).
- [ ] **Visibilidade por seção:** se o documento for `internal`, todos os chunks são `internal`. Se o documento for `public`, verificar se qualquer heading na pilha casa com `internal_heading_patterns` (ou marcação `<!-- visibility: internal -->`); se casar, marcar o chunk (e subseções filhas) como `internal`.
- [ ] **Unidades atômicas** que nunca são cortadas no meio: tabelas, blocos de código, listas curtas.
- [ ] Tamanho máximo inicial: ~1200 a 1600 caracteres (cerca de 300 a 400 tokens em português) — chunks mais focalizados aumentam a precisão vetorial e podem ser expandidos para a seção vizinha (*Small-to-Big*) na etapa 03. Se a seção passar do limite, dividir por parágrafo.
- [ ] Tabelas grandes: dividir por grupos de linhas **repetindo o cabeçalho** em cada pedaço.
- [ ] Chunks muito pequenos (menos de ~200 caracteres) são fundidos com o vizinho da mesma seção **e mesma `visibility`**.
- [ ] Sem sobreposição (*overlap*) por padrão. A estrutura de headings + expansão *Small-to-Big* já dão contexto. Se o diagnóstico da etapa 04 apontar perda de contexto, testar ~100 a 150 caracteres.
- [ ] **Texto usado no embedding:** `f"[{doc_title}] {heading_path}\n{content}"`. Incluir o título do documento evita ambiguidade em seções genéricas como *“Validações”* ou *“Campos obrigatórios”*.
- [ ] Guardar em `metadata.images` a lista de imagens presentes naquela seção (para o frontend poder exibir prints de telas/menus ao lado das fontes na etapa 08).
- [ ] Documento mal estruturado (títulos em negrito em vez de estilos de heading): detectar seções gigantes e dividir por tamanho, registrando um aviso.

### 4. Diagramas Mermaid

Código cru (`A --> B`) tem pouca semântica e gera embeddings ruins. A estratégia é indexar uma **descrição em linguagem natural** e guardar o código original como metadado.

- [ ] Extrair diagramas de arquivos `.mmd`/`.mermaid` e de blocos ` ```mermaid ` dentro de markdown.
- [ ] `mermaid.py` com parsers por tipo:
  - **`flowchart`/`graph`**: nós (com rótulo e forma: retângulo, decisão `{}`, arredondado `()`), arestas (`-->`, `---`, `-.->`, `==>`), rótulos de aresta (`|texto|` e `-- texto -->`), `subgraph`.
  - **`sequenceDiagram`**: mensagens (`A->>B: texto`) viram “A envia ‘texto’ para B”.
  - **`stateDiagram`**: transições (`A --> B : evento`).
  - **Outros tipos**: indexar o código cru junto do contexto (título do documento/seção e parágrafo anterior) e registrar aviso.
- [ ] Exemplo de entrada e saída:

```
flowchart TD
  A[Usuário envia formulário] --> B{Dados válidos?}
  B -->|Sim| C[Salvar cadastro]
  B -->|Não| D[Exibir erros]
```

```
Fluxo “Cadastro” (flowchart, de cima para baixo).
- De “Usuário envia formulário” vai para “Dados válidos?” (decisão).
- De “Dados válidos?”, quando “Sim”, vai para “Salvar cadastro”.
- De “Dados válidos?”, quando “Não”, vai para “Exibir erros”.
```

- [ ] Chunk de Mermaid: `source_type = 'mermaid'`, `content` = descrição (mais o título do documento/seção onde o diagrama aparece), `metadata.raw` = código original, `metadata.diagram_type`, herdando `project_id` e `visibility` da seção pai.
- [ ] Diagramas grandes: um chunk por `subgraph` mais um chunk de visão geral.
- [ ] Testes com **arquivos de referência (golden files)**: pelo menos 10 diagramas reais do corpus, com a descrição esperada.

### 5. Esquema do banco (`migrations/001_init.sql`)

Inclui `unaccent`, configuração `pt_unaccent` e `tsvector` ponderado (`setweight`) via trigger (pois `unaccent` no Postgres é `STABLE`, não `IMMUTABLE`, evitando erro em colunas `GENERATED ALWAYS`):

```sql
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS unaccent;

-- Configuração de busca em português tolerante a acentos
CREATE TEXT SEARCH CONFIGURATION pt_unaccent (COPY = pg_catalog.portuguese);
ALTER TEXT SEARCH CONFIGURATION pt_unaccent
  ALTER MAPPING FOR hword, hword_part, word
  WITH unaccent, portuguese_stem;

CREATE TABLE projects (
  id            serial PRIMARY KEY,
  slug          text UNIQUE NOT NULL,     -- ex.: projeto-principal
  name          text NOT NULL,
  description   text NOT NULL DEFAULT '',
  is_active     boolean NOT NULL DEFAULT true,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE documents (
  id            serial PRIMARY KEY,
  project_id    integer NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  doc_key       text NOT NULL,            -- id do manifesto ou caminho relativo
  title         text NOT NULL DEFAULT '', -- título legível (ex.: Cadastro de Cliente)
  source_path   text NOT NULL,
  source_type   text NOT NULL,            -- docx | md | pdf | mermaid
  visibility    text NOT NULL DEFAULT 'public'
                CHECK (visibility IN ('public', 'internal')),
  content_hash  text NOT NULL,
  ingested_at   timestamptz NOT NULL DEFAULT now(),
  UNIQUE (project_id, doc_key)
);

CREATE TABLE chunks (
  id            bigserial PRIMARY KEY,
  project_id    integer NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  document_id   integer NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  ordinal       integer NOT NULL,
  doc_title     text NOT NULL DEFAULT '',
  heading_path  text NOT NULL DEFAULT '',
  source_type   text NOT NULL,
  visibility    text NOT NULL DEFAULT 'public'
                CHECK (visibility IN ('public', 'internal')),
  content       text NOT NULL,
  metadata      jsonb NOT NULL DEFAULT '{}'::jsonb,
  embedding     vector(1024) NOT NULL,
  tsv           tsvector,
  UNIQUE (document_id, ordinal)
);

-- Peso A: título do documento + caminho de headings (pt_unaccent)
-- Peso B: conteúdo normalizado em português sem acentos (pt_unaccent)
-- Peso C: conteúdo literal sem stemming (simple) para nomes de tabelas, jobs, siglas e endpoints
CREATE OR REPLACE FUNCTION chunks_update_tsv() RETURNS trigger AS $$
BEGIN
  NEW.tsv :=
    setweight(to_tsvector('pt_unaccent', coalesce(NEW.doc_title, '') || ' ' || coalesce(NEW.heading_path, '')), 'A') ||
    setweight(to_tsvector('pt_unaccent', coalesce(NEW.content, '')), 'B') ||
    setweight(to_tsvector('simple', coalesce(NEW.content, '')), 'C');
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER chunks_tsv_trigger
  BEFORE INSERT OR UPDATE OF doc_title, heading_path, content
  ON chunks
  FOR EACH ROW
  EXECUTE FUNCTION chunks_update_tsv();

CREATE INDEX documents_project_idx ON documents (project_id);
CREATE INDEX chunks_project_vis_idx ON chunks (project_id, visibility);
CREATE INDEX chunks_tsv_idx ON chunks USING gin (tsv);
-- Opcional (deixar por último; com poucos milhares de chunks a busca exata já é rápida):
-- CREATE INDEX chunks_embedding_idx ON chunks USING hnsw (embedding vector_cosine_ops);
```

Nota de projeto: `project_id`, `visibility` e `doc_title` ficam desnormalizados em `chunks` para que ambos os ramos da busca híbrida (etapa 03) filtrem direto na tabela sem JOIN extra e sem risco de vazamento entre projetos ou perfis.

- [ ] Aplicar a migração com um comando simples (`rag db migrate`), mantendo controle de migrações aplicadas (tabela `schema_migrations`).

### 6. Embeddings

- [ ] `embeddings.py`: cliente HTTP para `POST /api/embed` do Ollama, com lotes de 16 a 32 textos.
- [ ] Modelo `bge-m3` não exige prefixos de instrução.
- [ ] Registrar o tempo de indexação por documento e total, pois entra no relatório de diagnóstico.

### 7. Idempotência

- [ ] Guardar `content_hash` do documento canônico **combinado com sua `visibility`, `title` e os `internal_heading_patterns` ativos**, para que mudar uma regra de visibilidade no manifesto reindexe o documento automaticamente.
- [ ] Se não mudou, pular.
- [ ] Se mudou: em uma transação, apagar os chunks do documento e reinserir os novos.
- [ ] `rag ingest --project <slug> --force` reprocessa todo o projeto; `--all` processa todos os projetos ativos em `corpus/`.

### 8. Comandos de CLI

| Comando | Função |
|---|---|
| `rag db migrate` | Aplica migrações SQL pendentes |
| `rag inventory --project <slug>` | Lista arquivos, tipos, visibilidade e duplicatas |
| `rag ingest [--project <slug> \| --all] [--path P] [--force]` | Converte, extrai imagens, fatia, gera embeddings e grava |
| `rag stats [--project <slug>]` | Nº de documentos e chunks por projeto/visibilidade, distribuição de tamanhos, imagens sem alt-text, % de Mermaid com descrição |
| `rag sample N [--project <slug>]` | Mostra N chunks aleatórios para inspeção manual |

### 9. Testes

- [ ] Chunker: nenhum chunk acima do limite; `doc_title` + `heading_path` corretos; tabelas íntegras; cabeçalho repetido nas tabelas divididas; `internal_heading_patterns` marca corretamente a seção e suas subseções como `internal` sem fundir chunks `public` com `internal`.
- [ ] Mermaid: golden files.
- [ ] Pipeline: reingestão do mesmo arquivo não duplica chunks; dois projetos podem ter documentos com o mesmo `doc_key` sem conflito; busca sem acento casa com texto acentuado no `tsv` ponderado.

## Entregáveis

- Módulos `ingest/`, `embeddings.py`, migração `001_init.sql`, comandos de CLI.
- Projeto inicial completo indexado no banco.

## Marco M1

- `rag ingest --project <slug>` roda do início ao fim sem erro no corpus real do primeiro projeto.
- `rag stats` não mostra chunks vazios nem gigantes fora do esperado, e exibe corretamente a contagem `public` vs `internal` e de imagens extraídas.
- `rag sample 20` foi lido por você: sem lixo de formatação (sumário, rodapé, marcadores soltos) e com `doc_title` + `heading_path` coerentes.
- Todos os diagramas Mermaid têm descrição gerada (ou aviso explícito de tipo não suportado).

## Armadilhas

- **Sumário e índice do docx** viram chunks inúteis que poluem a busca. Remova.
- **Cabeçalho e rodapé repetidos** em cada página do PDF/docx aparecem em muitos chunks. Remova antes de fatiar.
- **Títulos sem estilo de heading** produzem seções enormes.
- **Regex de Mermaid frágil:** cada forma de nó (`[ ]`, `( )`, `{ }`, `(( ))`, `[[ ]]`) precisa de teste. Prefira um parser pequeno por tipo de diagrama a uma regex gigante.
- **Duplicatas entre formatos** inflam os resultados com o mesmo trecho repetido. O manifesto resolve.
- **Documento ou seção técnica esquecida como `public`:** revise o `manifest.yaml` e os `internal_heading_patterns` antes de liberar acesso a usuários `cliente`.
- **Fundir chunk `public` com vizinho `internal`:** o agrupamento de chunks pequenos deve respeitar estritamente a fronteira de `visibility`.

## Próxima etapa

`03-recuperacao-hibrida.md`
