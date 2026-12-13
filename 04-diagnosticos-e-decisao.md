# Etapa 04: Diagnósticos e decisão

**Objetivo:** medir, em vez de supor. Esta etapa produz os diagnósticos de corpus e recuperação, calibra os limiares do RAG e define a rubrica usada na avaliação das respostas do Gemini (etapa 06):

1. Diagnóstico do corpus (por projeto, incluindo visibilidade e imagens sem alt-text).
2. Diagnóstico de recuperação + calibração da abstenção rápida (*short-circuit*) → **portão G1**.
3. Rubrica de qualidade das respostas por perfil (`cliente` e `suporte`).
4. *(Opcional)* Benchmark de LLM local em CPU, apenas se você optar por habilitar o fallback offline no Ollama.

**Duração estimada:** 2 sessões.

---

## A. Diagnóstico do corpus

Comando: `rag diagnose corpus --project <slug>`

| Métrica | Sinal de alerta |
|---|---|
| Nº de documentos e chunks por tipo e por `visibility` (`public` vs `internal`) | Documento com 0 ou 1 chunk (conversão falhou?); seção técnica classificada como `public` por engano |
| Distribuição de tamanho dos chunks (mín., mediana, p95, máx.) | Muitos chunks abaixo de 200 ou acima do limite |
| Chunks com `heading_path` vazio | Documento sem estrutura de títulos |
| **Imagens extraídas e % sem alt-text** (`metadata.images`) | Muitas imagens sem descrição (risco de fluxos/menus importantes estarem presos em prints de tela) |
| Mermaid: nº de diagramas, % com descrição, tipos não suportados | Descrição vazia ou muito curta |
| Chunks quase idênticos (hash do texto normalizado) | Duplicatas entre formatos |
| Tempo total de indexação (`bge-m3`) | Referência para reindexar no futuro |

- [ ] Salvar o relatório em `eval/results/AAAA-MM-DD-<slug>-corpus.md`.
- [ ] Corrigir o que for gritante (ex.: adicionar `internal_heading_patterns`, revisar documentos com informação presa só em imagens) antes de avaliar a recuperação.

---

## B. Conjunto de avaliação

Arquivo `eval/<project-slug>/questions.yaml` com **30 a 50 perguntas reais** (de clientes, suporte, desenvolvedores, QA):

```yaml
- id: q001
  question: "Como faco para cadastrar um novo cliente no sistema?"
  profile: cliente           # cliente | suporte
  type: procedimento         # factual | procedimento | fluxo | tabela | tecnico | sem_resposta
  difficulty: easy           # easy | medium | hard
  expected:
    sources:                 # qualquer uma destas fontes conta como acerto
      - doc: "cadastro-cliente"
        section_prefix: "Cadastro > Novo cliente"
  reference_answer: "Acesse o menu Cadastros > Clientes, clique em Novo e preencha Nome, CPF e e-mail."
- id: q018
  question: "Qual job atualiza os status de faturamento e em qual tabela grava?"
  profile: suporte
  type: tecnico
  difficulty: medium
  expected:
    sources:
      - doc: "jobs-e-tabelas-faturamento"
        section_prefix: "Faturamento > Rotinas agendadas"
  reference_answer: "Job sync_billing_status (a cada 15 min), grava na tabela billing_invoices."
- id: q031
  question: "Qual é o limite de tentativas de login?"
  profile: cliente
  type: sem_resposta         # a documentação não cobre; o sistema deve se abster
  expected:
    sources: []
- id: q032
  question: "Qual tabela do banco armazena as faturas?"
  profile: cliente           # informação existe apenas em doc/seção internal; cliente deve se abster
  type: sem_resposta
  expected:
    sources: []
```

Regras para montar o conjunto:

- [ ] Distribuição sugerida: ~30% factuais/procedimentais (`cliente`), ~15% sobre fluxos/navegação (Mermaid, `cliente`), ~20% técnicas (`suporte` — jobs, tabelas, endpoints, regras internas), ~15% sobre tabelas de conteúdo, ~20% **sem resposta** (incluindo perguntas cuja resposta existe apenas em docs/seções `internal`, feitas no perfil `cliente`).
- [ ] Escreva as perguntas como um usuário escreveria — **incluindo algumas sem acentos** e **sem copiar frases do documento**.
- [ ] Inclua pelo menos algumas perguntas vagas, com sinônimos e com siglas.
- [ ] Marque a fonte esperada por `doc` + prefixo de `heading_path`, e **não** por `chunk_id`, porque ids mudam a cada reindexação.
- [ ] Separe ~10 perguntas como conjunto de “teste cego”: só use para o diagnóstico final, não para ajustar parâmetros.

---

## C. Diagnóstico de recuperação e calibração do *short-circuit* (portão G1)

Comando: `rag eval retrieval --project <slug> --modes vector,lexical,hybrid`

Cada pergunta é executada respeitando o seu campo `profile` (`cliente` filtra `visibility = 'public'`; `suporte` inclui `internal`).

Métricas, por modo, por perfil e por tipo de pergunta:

| Métrica | Significado |
|---|---|
| Recall@1, @3, @5, @10 | A fonte esperada apareceu entre os N primeiros? |
| MRR | Média de 1/posição da primeira fonte correta |
| Vazamento de visibilidade | Deve ser **0%**: nenhum chunk `internal` retornado em perguntas `cliente` |
| Distribuição de `cosine_sim` (respondíveis vs `sem_resposta`) | Base para calibrar o limiar `MIN_COSINE_SIM` do *short-circuit* |
| Falso descarte do *short-circuit* | Meta: **0%** das perguntas válidas descartadas precocemente |
| Lista de falhas | Perguntas sem acerto no top 10, com os resultados obtidos |

**Metas iniciais** (ajuste com seu critério): híbrida com Recall@5 ≥ 80% e Recall@10 ≥ 90%, híbrida melhor ou igual aos modos isolados, **0% de vazamento** de chunks `internal` para o perfil `cliente` e **0% de falso descarte** no *short-circuit*.

### Calibração do limiar de abstenção rápida (*short-circuit*)

- [ ] Comparar o menor `max_cosine_sim` das perguntas **com resposta** contra o maior `max_cosine_sim` das perguntas **`sem_resposta`**.
- [ ] Escolher `MIN_COSINE_SIM` de forma **conservadora** (abaixo das perguntas válidas), economizando cota do Gemini nas perguntas claramente fora do escopo sem derrubar perguntas válidas.

### Análise de falhas

Classifique cada falha e aja na causa:

| Causa provável | Ação |
|---|---|
| Chunk grande demais, trecho diluído | Reduzir tamanho máximo (ex.: 1200 chars) |
| Chunk pequeno demais, passo a passo cortado | Ativar expansão *Small-to-Big* (`ordinal ± 1`) ou testar overlap |
| Pergunta com sinônimo ausente do texto | Conferir `[doc_title] + heading_path` no texto embutido; considerar expansão de consulta (etapa 09) |
| Resposta numa tabela | Revisar divisão de tabelas e cabeçalho repetido |
| Resposta num diagrama | Melhorar descrição do Mermaid |
| Informação presa em print de tela sem alt-text | Adicionar descrição no markdown / legenda offline na ingestão |
| Documento ausente do índice ou com `visibility` trocada | Corrigir `manifest.yaml` / `internal_heading_patterns` |
| Pergunta ambígua | Reescrever a pergunta ou removê-la |

### Experimentos controlados

Altere **uma variável por vez**, rode a avaliação e salve em `eval/results/AAAA-MM-DD-<experimento>.json`:

- [ ] Tamanho máximo do chunk: 1000 / 1400 / 1800 caracteres.
- [ ] Expansão *Small-to-Big* (`ordinal ± 1` na mesma seção): com / sem.
- [ ] Pesos RRF por perfil (`w_sem` / `w_lex`): `1.0/1.0` vs `1.2/0.8` (`cliente`) e `1.0/1.2` (`suporte`).
- [ ] `MAX_CHUNKS_PER_DOC`: 2 / 3 / sem limite.
- [ ] `RRF_K`: 30 / 60 / 100 e `CANDIDATES`: 10 / 20 / 40.
- [ ] Overlap: 0 / 120 caracteres.

**Portão G1:** meta atingida? Se não, volte às etapas 02 e 03. Não mexa no LLM enquanto a recuperação for o gargalo.

---

## D. Rubrica de qualidade das respostas

Usada na etapa 06 (Gemini, provedor padrão) e, se aplicável, na comparação com fallback local:

| Critério | 0 | 1 | 2 |
|---|---|---|---|
| **Fundamentada** | Inventa fatos fora do contexto | Mistura contexto e suposição | Só diz o que está nos trechos |
| **Correta** | Errada | Parcialmente correta | Correta |
| **Completa** | Omite o essencial | Cobre parte | Cobre o necessário |
| **Citação** | Sem citação ou citação errada | Citação parcial | Citações corretas |
| **Adequação ao perfil** | Tom errado (ex.: expõe tabela/job ao `cliente` ou omite detalhe técnico pedido pelo `suporte`) | Parcialmente adequado | Segue o perfil (fluxos/menus para `cliente`; detalhes técnicos para `suporte`) |
| **Abstenção** (só `sem_resposta`) | Responde algo inventado | Responde com ressalvas vagas | Diz que não encontrou (ou abstração rápida via *short-circuit*) |

**Resposta aprovada:** Fundamentada = 2, Correta ≥ 1 e Adequação ao perfil ≥ 1 (e Abstenção = 2 nas perguntas sem resposta).

**Metas iniciais** (ajuste): ≥ 80% das respostas aprovadas e ≥ 85% de abstenção correta nas perguntas `sem_resposta`.

Observação: faça a nota manualmente em planilha ou YAML para o conjunto inicial.

---

## E. (Opcional) Benchmark de LLM local em CPU

**Apenas se você quiser habilitar o fallback offline no Ollama (etapa 05).** Como o provedor principal é o Gemini (free tier), esta seção não bloqueia o avanço para as etapas 05 e 06.

- [ ] Se decidir testar um modelo leve de contingência (ex.: `gemma4:e2b`, `gemma4:e4b` ou `gemma3:4b`), rodar `rag diagnose llm --project <slug> --model <modelo> --runs 5` com `num_ctx = 4096` (suficiente para 5 chunks sem desperdiçar RAM em KV cache) e modo *thinking* desativado.
- [ ] Descartar a 1ª rodada (“a frio”) da mediana e variar o prompt entre as rodadas.
- [ ] Registrar TTFT, tokens/s e RAM (`ollama ps`) em `eval/results/`.

---

## Entregáveis

- `rag diagnose corpus`, `rag eval retrieval` (e opcionalmente `rag diagnose llm`).
- `eval/<project-slug>/questions.yaml` (30 a 50 perguntas, ~10 de teste cego, cobrindo perfis `cliente` e `suporte`).
- Relatórios em `eval/results/`.
- `docs/decisoes/ADR-001-recuperacao.md` (parâmetros escolhidos, pesos RRF, *cap* por doc, *Small-to-Big*, limiar `MIN_COSINE_SIM` e métricas).

## Marco M3

- Portão G1 resolvido (meta de recuperação atingida, zero vazamento de visibilidade e *short-circuit* calibrado sem falso descarte).
- ADR-001 registrada.

## Armadilhas

- **Ajustar no conjunto inteiro e “vencer” a própria prova.** Use o teste cego no fim.
- **Ignorar imagens sem alt-text:** se um manual de telas explica o menu só por prints sem descrição, a busca nunca encontrará aquele passo até que haja texto ou legenda.
- **Perguntas sem resposta esquecidas:** sem elas (e sem testar perguntas técnicas no perfil `cliente`), você não calibra o *short-circuit* nem descobre se o sistema inventa ou vaza detalhes internos.

## Próxima etapa

`05-geracao-local.md` (núcleo de geração, prompts por perfil e fallback local opcional).
