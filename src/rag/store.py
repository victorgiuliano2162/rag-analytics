"""Persistência de projetos, documentos, chunks e busca híbrida (vetorial + lexical + RRF)."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np
import psycopg
from numpy.typing import NDArray

from rag._typing import as_str_dict, empty_str_dict, trusted_sql

Visibility = Literal["public", "internal"]
SearchMode = Literal["vector", "lexical", "hybrid"]
PromptProfile = Literal["cliente", "suporte"]


@dataclass(slots=True)
class ProjectRecord:
    """Registro de projeto no banco."""

    id: int
    slug: str
    name: str
    description: str
    is_active: bool


@dataclass(slots=True)
class SearchFilters:
    """Filtros obrigatórios de isolamento e opcionais de busca."""

    project_id: int
    allowed_visibilities: tuple[Visibility, ...]
    source_types: list[str] | None = None
    doc_keys: list[str] | None = None


@dataclass(slots=True)
class RetrievedChunk:
    """Trecho retornado pela busca com scores e metadados."""

    id: int
    project_id: int
    document_id: int
    doc_key: str
    doc_title: str
    ordinal: int
    heading_path: str
    source_type: str
    visibility: Visibility
    content: str
    metadata: dict[str, Any] = field(default_factory=empty_str_dict)
    score: float = 0.0
    cosine_sim: float = 0.0
    rank_vector: int | None = None
    rank_lexical: int | None = None
    lexical_score: float | None = None
    expanded_content: str | None = None

    def effective_text(self) -> str:
        """Retorna o texto expandido (Small-to-Big) se presente, ou o próprio conteúdo."""
        return self.expanded_content if self.expanded_content else self.content


def default_rrf_weights(profile: PromptProfile) -> tuple[float, float]:
    """Pesos RRF padrão (w_sem, w_lex) por perfil de audiência."""
    if profile == "cliente":
        return (1.2, 0.8)
    return (1.0, 1.2)


def ensure_project(
    conn: psycopg.Connection[Any],
    *,
    slug: str,
    name: str,
    description: str = "",
) -> ProjectRecord:
    """Garante existência do projeto no banco (UPSERT preservando descrição não vazia)."""
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO projects (slug, name, description)
            VALUES (%s, %s, %s)
            ON CONFLICT (slug) DO UPDATE
              SET name = EXCLUDED.name,
                  description = CASE
                    WHEN EXCLUDED.description <> '' THEN EXCLUDED.description
                    ELSE projects.description
                  END,
                  updated_at = now()
            RETURNING id, slug, name, description, is_active
            """,
            (slug, name, description),
        )
        row = cur.fetchone()
        assert row is not None
        return ProjectRecord(
            id=int(row[0]),
            slug=str(row[1]),
            name=str(row[2]),
            description=str(row[3]),
            is_active=bool(row[4]),
        )


def get_project_by_slug(conn: psycopg.Connection[Any], slug: str) -> ProjectRecord | None:
    """Busca projeto pelo slug."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, slug, name, description, is_active FROM projects WHERE slug = %s",
            (slug,),
        )
        row = cur.fetchone()
        if row is None:
            return None
        return ProjectRecord(
            id=int(row[0]),
            slug=str(row[1]),
            name=str(row[2]),
            description=str(row[3]),
            is_active=bool(row[4]),
        )


def _build_optional_where(
    filters: SearchFilters,
    alias: str,
    params: dict[str, Any],
) -> str:
    prefix = f"{alias}." if alias else ""
    clauses: list[str] = []
    if filters.source_types:
        params["source_types"] = list(filters.source_types)
        clauses.append(f"AND {prefix}source_type = ANY(%(source_types)s)")
    if filters.doc_keys:
        params["doc_keys"] = list(filters.doc_keys)
        clauses.append(
            f"AND {prefix}document_id IN ("
            "SELECT id FROM documents "
            "WHERE project_id = %(project_id)s AND is_active = true AND doc_key = ANY(%(doc_keys)s)"
            ")"
        )
    return " ".join(clauses)


def _apply_doc_cap(
    chunks: Sequence[RetrievedChunk],
    top_k: int,
    max_per_doc: int,
) -> list[RetrievedChunk]:
    """Limita a quantidade máxima de chunks por documento para preservar diversidade."""
    selected: list[RetrievedChunk] = []
    counts: dict[int, int] = {}
    overflow: list[RetrievedChunk] = []
    for ch in chunks:
        c = counts.get(ch.document_id, 0)
        if c < max_per_doc:
            selected.append(ch)
            counts[ch.document_id] = c + 1
            if len(selected) >= top_k:
                return selected
        else:
            overflow.append(ch)
    for ch in overflow:
        if len(selected) >= top_k:
            break
        selected.append(ch)
    return selected


def search_vector(
    conn: psycopg.Connection[Any],
    qvec: NDArray[np.float32],
    n: int,
    filters: SearchFilters,
) -> list[RetrievedChunk]:
    """Busca puramente semântica por distância de cosseno."""
    params: dict[str, Any] = {
        "qvec": qvec,
        "project_id": filters.project_id,
        "visibilities": list(filters.allowed_visibilities),
        "n": n,
    }
    opt = _build_optional_where(filters, "c", params)
    query_str = f"""
        SELECT c.id, c.project_id, c.document_id, d.doc_key, c.doc_title, c.ordinal,
               c.heading_path, c.source_type, c.visibility, c.content, c.metadata,
               1 - (c.embedding <=> %(qvec)s) AS cosine_sim,
               ROW_NUMBER() OVER (ORDER BY c.embedding <=> %(qvec)s) AS rnk
        FROM chunks c
        JOIN documents d ON d.id = c.document_id
        WHERE c.project_id = %(project_id)s
          AND d.is_active = true
          AND c.visibility = ANY(%(visibilities)s)
          {opt}
        ORDER BY c.embedding <=> %(qvec)s
        LIMIT %(n)s
    """
    with conn.cursor() as cur:
        cur.execute(trusted_sql(query_str), params)
        rows = cur.fetchall()
    return [
        RetrievedChunk(
            id=int(r[0]),
            project_id=int(r[1]),
            document_id=int(r[2]),
            doc_key=str(r[3]),
            doc_title=str(r[4]),
            ordinal=int(r[5]),
            heading_path=str(r[6]),
            source_type=str(r[7]),
            visibility="internal" if str(r[8]) == "internal" else "public",
            content=str(r[9]),
            metadata=as_str_dict(r[10]),
            score=float(r[11]),
            cosine_sim=float(r[11]),
            rank_vector=int(r[12]),
        )
        for r in rows
    ]


def search_lexical(
    conn: psycopg.Connection[Any],
    query: str,
    n: int,
    filters: SearchFilters,
) -> list[RetrievedChunk]:
    """Busca puramente lexical usando pt_unaccent + ts_rank_cd normalizado."""
    params: dict[str, Any] = {
        "q": query,
        "project_id": filters.project_id,
        "visibilities": list(filters.allowed_visibilities),
        "n": n,
    }
    opt = _build_optional_where(filters, "c", params)
    query_str = f"""
        SELECT c.id, c.project_id, c.document_id, d.doc_key, c.doc_title, c.ordinal,
               c.heading_path, c.source_type, c.visibility, c.content, c.metadata,
               ts_rank_cd(c.tsv, q.query, 32) AS lex_rank,
               ROW_NUMBER() OVER (ORDER BY ts_rank_cd(c.tsv, q.query, 32) DESC) AS rnk
        FROM chunks c
        JOIN documents d ON d.id = c.document_id
        CROSS JOIN LATERAL (
          SELECT replace(
            websearch_to_tsquery('pt_unaccent', %(q)s)::text, '&', '|'
          )::tsquery AS query
        ) q
        WHERE c.project_id = %(project_id)s
          AND d.is_active = true
          AND c.visibility = ANY(%(visibilities)s)
          {opt}
          AND q.query <> ''::tsquery
          AND c.tsv @@ q.query
        ORDER BY ts_rank_cd(c.tsv, q.query, 32) DESC
        LIMIT %(n)s
    """
    with conn.cursor() as cur:
        cur.execute(trusted_sql(query_str), params)
        rows = cur.fetchall()
    return [
        RetrievedChunk(
            id=int(r[0]),
            project_id=int(r[1]),
            document_id=int(r[2]),
            doc_key=str(r[3]),
            doc_title=str(r[4]),
            ordinal=int(r[5]),
            heading_path=str(r[6]),
            source_type=str(r[7]),
            visibility="internal" if str(r[8]) == "internal" else "public",
            content=str(r[9]),
            metadata=as_str_dict(r[10]),
            score=float(r[11]),
            lexical_score=float(r[11]),
            rank_lexical=int(r[12]),
        )
        for r in rows
    ]


def _hybrid_sql_and_params(
    query: str,
    qvec: NDArray[np.float32],
    *,
    n: int,
    k: int,
    top: int,
    filters: SearchFilters,
    w_sem: float,
    w_lex: float,
) -> tuple[str, dict[str, Any]]:
    params: dict[str, Any] = {
        "q": query,
        "qvec": qvec,
        "project_id": filters.project_id,
        "visibilities": list(filters.allowed_visibilities),
        "n": n,
        "k": float(k),
        "w_sem": float(w_sem),
        "w_lex": float(w_lex),
        "candidate_pool": max(top * 3, top),
    }
    opt_sem = _build_optional_where(filters, "c", params)
    opt_lex = _build_optional_where(filters, "c", params)
    query_str = f"""
        WITH sem AS (
          SELECT c.id,
                 1 - (c.embedding <=> %(qvec)s) AS cosine_sim,
                 ROW_NUMBER() OVER (ORDER BY c.embedding <=> %(qvec)s) AS rnk
          FROM chunks c
          JOIN documents d ON d.id = c.document_id
          WHERE c.project_id = %(project_id)s
            AND d.is_active = true
            AND c.visibility = ANY(%(visibilities)s)
            {opt_sem}
          ORDER BY c.embedding <=> %(qvec)s
          LIMIT %(n)s
        ),
        lex AS (
          SELECT c.id,
                 ts_rank_cd(c.tsv, q.query, 32) AS lex_rank,
                 ROW_NUMBER() OVER (ORDER BY ts_rank_cd(c.tsv, q.query, 32) DESC) AS rnk
          FROM chunks c
          JOIN documents d ON d.id = c.document_id
          CROSS JOIN LATERAL (
            SELECT replace(
              websearch_to_tsquery('pt_unaccent', %(q)s)::text, '&', '|'
            )::tsquery AS query
          ) q
          WHERE c.project_id = %(project_id)s
            AND d.is_active = true
            AND c.visibility = ANY(%(visibilities)s)
            {opt_lex}
            AND q.query <> ''::tsquery
            AND c.tsv @@ q.query
          ORDER BY ts_rank_cd(c.tsv, q.query, 32) DESC
          LIMIT %(n)s
        )
        SELECT c.id, c.project_id, c.document_id, d.doc_key, c.doc_title, c.ordinal,
               c.heading_path, c.source_type, c.visibility, c.content, c.metadata,
               COALESCE(%(w_sem)s / (%(k)s + sem.rnk), 0)
                 + COALESCE(%(w_lex)s / (%(k)s + lex.rnk), 0) AS score,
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
        LIMIT %(candidate_pool)s
    """
    return query_str, params


def _rows_to_retrieved(rows: Sequence[tuple[Any, ...]]) -> list[RetrievedChunk]:
    items: list[RetrievedChunk] = []
    for r in rows:
        vis: Visibility = "internal" if str(r[8]) == "internal" else "public"
        items.append(
            RetrievedChunk(
                id=int(r[0]),
                project_id=int(r[1]),
                document_id=int(r[2]),
                doc_key=str(r[3]),
                doc_title=str(r[4]),
                ordinal=int(r[5]),
                heading_path=str(r[6]),
                source_type=str(r[7]),
                visibility=vis,
                content=str(r[9]),
                metadata=as_str_dict(r[10]),
                score=float(r[11]),
                cosine_sim=float(r[12]),
                rank_vector=int(r[13]) if r[13] is not None else None,
                rank_lexical=int(r[14]) if r[14] is not None else None,
                lexical_score=float(r[15]) if r[15] is not None else None,
            )
        )
    return items


def expand_neighbors_sync(
    conn: psycopg.Connection[Any],
    chunks: list[RetrievedChunk],
    filters: SearchFilters,
    *,
    max_expand: int = 2,
    max_expanded_chars: int = 2600,
) -> None:
    """Expande Small-to-Big (ordinal +- 1 da mesma seção e visibilidade) nos melhores chunks."""
    existing_ids = {c.id for c in chunks}
    for ch in chunks[:max_expand]:
        if ch.source_type == "mermaid":
            continue
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, ordinal, content
                FROM chunks
                WHERE project_id = %s
                  AND document_id = %s
                  AND heading_path = %s
                  AND visibility = ANY(%s)
                  AND ordinal IN (%s, %s)
                  AND source_type <> 'mermaid'
                ORDER BY ordinal
                """,
                (
                    filters.project_id,
                    ch.document_id,
                    ch.heading_path,
                    list(filters.allowed_visibilities),
                    ch.ordinal - 1,
                    ch.ordinal + 1,
                ),
            )
            neighbors = cur.fetchall()
        parts: list[tuple[int, str]] = [(ch.ordinal, ch.content)]
        for nb_id, nb_ord, nb_text in neighbors:
            if int(nb_id) in existing_ids:
                continue
            parts.append((int(nb_ord), str(nb_text)))
        if len(parts) > 1:
            parts.sort(key=lambda item: item[0])
            merged = "\n\n".join(text for _, text in parts)
            if len(merged) <= max_expanded_chars:
                ch.expanded_content = merged


async def expand_neighbors_async(
    conn: psycopg.AsyncConnection[Any],
    chunks: list[RetrievedChunk],
    filters: SearchFilters,
    *,
    max_expand: int = 2,
    max_expanded_chars: int = 2600,
) -> None:
    """Versão assíncrona da expansão Small-to-Big para o endpoint SSE."""
    existing_ids = {c.id for c in chunks}
    for ch in chunks[:max_expand]:
        if ch.source_type == "mermaid":
            continue
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT id, ordinal, content
                FROM chunks
                WHERE project_id = %s
                  AND document_id = %s
                  AND heading_path = %s
                  AND visibility = ANY(%s)
                  AND ordinal IN (%s, %s)
                  AND source_type <> 'mermaid'
                ORDER BY ordinal
                """,
                (
                    filters.project_id,
                    ch.document_id,
                    ch.heading_path,
                    list(filters.allowed_visibilities),
                    ch.ordinal - 1,
                    ch.ordinal + 1,
                ),
            )
            neighbors = await cur.fetchall()
        parts: list[tuple[int, str]] = [(ch.ordinal, ch.content)]
        for nb_id, nb_ord, nb_text in neighbors:
            if int(nb_id) in existing_ids:
                continue
            parts.append((int(nb_ord), str(nb_text)))
        if len(parts) > 1:
            parts.sort(key=lambda item: item[0])
            merged = "\n\n".join(text for _, text in parts)
            if len(merged) <= max_expanded_chars:
                ch.expanded_content = merged


def search_hybrid(
    conn: psycopg.Connection[Any],
    query: str,
    qvec: NDArray[np.float32],
    *,
    n: int = 20,
    k: int = 60,
    top: int = 5,
    filters: SearchFilters,
    w_sem: float = 1.0,
    w_lex: float = 1.0,
    max_per_doc: int = 3,
    expand_neighbors: bool = True,
) -> list[RetrievedChunk]:
    """Executa busca híbrida síncrona com RRF ponderado, cap por doc e Small-to-Big."""
    query_str, params = _hybrid_sql_and_params(
        query,
        qvec,
        n=n,
        k=k,
        top=top,
        filters=filters,
        w_sem=w_sem,
        w_lex=w_lex,
    )
    with conn.cursor() as cur:
        cur.execute(trusted_sql(query_str), params)
        rows = cur.fetchall()
    candidates = _rows_to_retrieved(rows)
    selected = _apply_doc_cap(candidates, top_k=top, max_per_doc=max_per_doc)
    if expand_neighbors and selected:
        expand_neighbors_sync(conn, selected, filters)
    return selected


async def search_hybrid_async(
    conn: psycopg.AsyncConnection[Any],
    query: str,
    qvec: NDArray[np.float32],
    *,
    n: int = 20,
    k: int = 60,
    top: int = 5,
    filters: SearchFilters,
    w_sem: float = 1.0,
    w_lex: float = 1.0,
    max_per_doc: int = 3,
    expand_neighbors: bool = True,
) -> list[RetrievedChunk]:
    """Executa busca híbrida assíncrona com RRF ponderado, cap por doc e Small-to-Big."""
    query_str, params = _hybrid_sql_and_params(
        query,
        qvec,
        n=n,
        k=k,
        top=top,
        filters=filters,
        w_sem=w_sem,
        w_lex=w_lex,
    )
    async with conn.cursor() as cur:
        await cur.execute(trusted_sql(query_str), params)
        rows = await cur.fetchall()
    candidates = _rows_to_retrieved(rows)
    selected = _apply_doc_cap(candidates, top_k=top, max_per_doc=max_per_doc)
    if expand_neighbors and selected:
        await expand_neighbors_async(conn, selected, filters)
    return selected


def should_short_circuit(
    results: Sequence[RetrievedChunk],
    *,
    min_cosine_sim: float = 0.35,
    min_lexical_score: float = 0.05,
) -> bool:
    """Decide se deve abster imediatamente antes de chamar o LLM (poupa cota e evita alucinação)."""
    if not results:
        return True
    max_cos = max(r.cosine_sim for r in results)
    has_strong_lexical = any(
        r.lexical_score is not None and r.lexical_score >= min_lexical_score for r in results
    )
    return max_cos < min_cosine_sim and not has_strong_lexical
