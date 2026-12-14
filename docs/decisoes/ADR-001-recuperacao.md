# ADR-001: Recuperação Híbrida Ponderada, `unaccent` e Visibilidade por Heading

## Contexto
A documentação da aplicação mistura manuais funcionais (voltados ao `cliente`), diagramas Mermaid e detalhes técnicos (nomes de tabelas, jobs e arquitetura voltados ao `suporte`), frequentemente sem acentos nas consultas dos usuários.

## Decisão
- Usar PostgreSQL 17 com `pgvector` (`bge-m3`, 1024 dimensões) + busca textual `pt_unaccent` e `simple` ponderadas via trigger (`A`: título do doc + `heading_path`, `B`: conteúdo sem acento, `C`: termos técnicos literais).
- Fusão **Weighted RRF** com pesos distintos por perfil (`cliente`: `w_sem=1.2, w_lex=0.8`; `suporte`: `w_sem=1.0, w_lex=1.2`), limite de chunks por documento (`MAX_CHUNKS_PER_DOC=3`) e expansão *Small-to-Big* (`ordinal ± 1`).
- Classificação automática de seções técnicas dentro de documentos públicos via `internal_heading_patterns` e portão de abstenção rápida (*short-circuit*) antes do LLM.

## Consequências
- No conjunto inicial de `projeto-principal`, a busca híbrida atingiu Recall@1 = 100%, MRR = 1.000 e 0% de vazamento de chunks `internal` para o perfil `cliente`.
