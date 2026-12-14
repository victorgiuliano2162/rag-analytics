"""Consultas SQL agregadas e exportação YAML para a Dashboard de Analytics (Etapa 08b)."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, cast

import numpy as np
import psycopg
import yaml
from numpy.typing import NDArray

from rag._typing import trusted_sql
from rag.analytics.clustering import (
    QuestionRowForCluster,
    QuestionSegment,
    SegmentSort,
    segment_questions,
)

Granularity = Literal["day", "week", "month"]
AnswerStatusFilter = Literal["answered", "abstained", "error"]
FeedbackFilter = Literal["positive", "negative", "none"]


@dataclass(slots=True)
class AnalyticsFilters:
    """Filtros combinados aplicados em todos os widgets de analytics."""

    from_dt: datetime | None = None
    to_dt: datetime | None = None
    granularity: Granularity = "day"
    project_slugs: list[str] | None = None
    roles: list[str] | None = None
    prompt_profiles: list[str] | None = None
    status: AnswerStatusFilter | None = None
    feedback: FeedbackFilter | None = None
    provider: str | None = None
    term: str | None = None


def _build_analytics_where(filters: AnalyticsFilters) -> tuple[str, dict[str, Any]]:
    clauses: list[str] = ["1=1"]
    params: dict[str, Any] = {}

    if filters.from_dt is not None:
        params["from_dt"] = filters.from_dt
        clauses.append("ql.created_at >= %(from_dt)s")
    if filters.to_dt is not None:
        params["to_dt"] = filters.to_dt
        clauses.append("ql.created_at <= %(to_dt)s")
    if filters.project_slugs:
        params["project_slugs"] = filters.project_slugs
        clauses.append("p.slug = ANY(%(project_slugs)s)")
    if filters.roles:
        params["roles"] = filters.roles
        clauses.append("ql.user_role = ANY(%(roles)s)")
    if filters.prompt_profiles:
        params["prompt_profiles"] = filters.prompt_profiles
        clauses.append("ql.prompt_profile = ANY(%(prompt_profiles)s)")
    if filters.status == "answered":
        clauses.append("ql.abstained = false AND ql.error_code IS NULL")
    elif filters.status == "abstained":
        clauses.append("ql.abstained = true")
    elif filters.status == "error":
        clauses.append("ql.error_code IS NOT NULL")

    if filters.feedback == "positive":
        clauses.append("ql.feedback = 1")
    elif filters.feedback == "negative":
        clauses.append("ql.feedback = -1")
    elif filters.feedback == "none":
        clauses.append("ql.feedback IS NULL")

    if filters.provider:
        params["provider"] = filters.provider
        clauses.append("ql.provider = %(provider)s")
    if filters.term and filters.term.strip():
        clean_term = filters.term.strip().lower()
        params["term_kw"] = clean_term
        params["term_like"] = f"%{clean_term}%"
        clauses.append("(%(term_kw)s = ANY(ql.keywords) OR lower(ql.question) LIKE %(term_like)s)")

    return (" AND ".join(clauses), params)


async def fetch_overview_async(
    conn: psycopg.AsyncConnection[Any],
    filters: AnalyticsFilters,
) -> dict[str, Any]:
    """Calcula KPIs gerais e distribuições por projeto, role e provedor."""
    where_sql, params = _build_analytics_where(filters)
    async with conn.cursor() as cur:
        await cur.execute(
            trusted_sql(
                f"""
                SELECT COUNT(*) AS total,
                       COUNT(DISTINCT ql.user_id) AS unique_users,
                       COUNT(*) FILTER (WHERE ql.abstained) AS abstained_cnt,
                       COUNT(*) FILTER (WHERE ql.error_code IS NOT NULL) AS error_cnt,
                       COUNT(*) FILTER (WHERE ql.feedback = 1) AS pos_cnt,
                       COUNT(*) FILTER (WHERE ql.feedback = -1) AS neg_cnt,
                       percentile_cont(0.5) WITHIN GROUP (ORDER BY ql.ttft_ms)
                         FILTER (WHERE ql.ttft_ms IS NOT NULL) AS p50_ttft,
                       percentile_cont(0.5) WITHIN GROUP (ORDER BY ql.total_ms)
                         FILTER (WHERE ql.total_ms IS NOT NULL) AS p50_total
                FROM query_logs ql
                JOIN projects p ON p.id = ql.project_id
                WHERE {where_sql}
                """
            ),
            params,
        )
        row = await cur.fetchone()
        assert row is not None
        total = int(row[0] or 0)
        unique_users = int(row[1] or 0)
        abstained_cnt = int(row[2] or 0)
        error_cnt = int(row[3] or 0)
        pos_cnt = int(row[4] or 0)
        neg_cnt = int(row[5] or 0)
        p50_ttft = int(round(float(row[6]))) if row[6] is not None else None
        p50_total = int(round(float(row[7]))) if row[7] is not None else None

        await cur.execute(
            trusted_sql(
                f"""
                SELECT p.slug, p.name, COUNT(*) AS cnt
                FROM query_logs ql
                JOIN projects p ON p.id = ql.project_id
                WHERE {where_sql}
                GROUP BY p.slug, p.name
                ORDER BY cnt DESC
                """
            ),
            params,
        )
        by_project = [
            {"slug": str(r[0]), "name": str(r[1]), "count": int(r[2])} for r in await cur.fetchall()
        ]

        await cur.execute(
            trusted_sql(
                f"""
                SELECT ql.user_role, COUNT(*) AS cnt
                FROM query_logs ql
                JOIN projects p ON p.id = ql.project_id
                WHERE {where_sql}
                GROUP BY ql.user_role
                ORDER BY cnt DESC
                """
            ),
            params,
        )
        by_role = [{"role": str(r[0]), "count": int(r[1])} for r in await cur.fetchall()]

        await cur.execute(
            trusted_sql(
                f"""
                SELECT COALESCE(ql.provider, 'unknown'), COUNT(*) AS cnt
                FROM query_logs ql
                JOIN projects p ON p.id = ql.project_id
                WHERE {where_sql}
                GROUP BY COALESCE(ql.provider, 'unknown')
                ORDER BY cnt DESC
                """
            ),
            params,
        )
        by_provider = [{"provider": str(r[0]), "count": int(r[1])} for r in await cur.fetchall()]

    eval_total = pos_cnt + neg_cnt
    return {
        "total_queries": total,
        "unique_users": unique_users,
        "abstention_rate": round((abstained_cnt / float(total)) * 100.0, 1) if total else 0.0,
        "error_rate": round((error_cnt / float(total)) * 100.0, 1) if total else 0.0,
        "positive_feedback": pos_cnt,
        "negative_feedback": neg_cnt,
        "approval_rate": round((pos_cnt / float(eval_total)) * 100.0, 1) if eval_total else None,
        "p50_ttft_ms": p50_ttft,
        "p50_total_ms": p50_total,
        "by_project": by_project,
        "by_role": by_role,
        "by_provider": by_provider,
    }


async def fetch_wordcloud_async(
    conn: psycopg.AsyncConnection[Any],
    filters: AnalyticsFilters,
    *,
    limit: int = 60,
) -> list[dict[str, Any]]:
    """Retorna os termos mais frequentes para a nuvem de palavras com contagem de abstenções."""
    where_sql, params = _build_analytics_where(filters)
    params["limit"] = limit
    async with conn.cursor() as cur:
        await cur.execute(
            trusted_sql(
                f"""
                SELECT kw AS term,
                       COUNT(*) AS frequency,
                       COUNT(*) FILTER (WHERE ql.abstained) AS abstained_count,
                       COUNT(*) FILTER (WHERE ql.feedback = -1) AS negative_count
                FROM query_logs ql
                JOIN projects p ON p.id = ql.project_id
                CROSS JOIN LATERAL unnest(ql.keywords) AS kw
                WHERE {where_sql}
                GROUP BY kw
                ORDER BY frequency DESC, kw ASC
                LIMIT %(limit)s
                """
            ),
            params,
        )
        rows = await cur.fetchall()
    return [
        {
            "term": str(r[0]),
            "frequency": int(r[1]),
            "abstained_count": int(r[2]),
            "negative_count": int(r[3]),
        }
        for r in rows
    ]


async def fetch_question_segments_async(
    conn: psycopg.AsyncConnection[Any],
    filters: AnalyticsFilters,
    *,
    sort_by: SegmentSort = "volume",
    max_rows: int = 1500,
) -> list[QuestionSegment]:
    """Busca consultas recentes filtradas e agrupa semanticamente usando os embeddings salvos."""
    where_sql, params = _build_analytics_where(filters)
    params["max_rows"] = max_rows
    async with conn.cursor() as cur:
        await cur.execute(
            trusted_sql(
                f"""
                SELECT ql.id, ql.question, ql.question_embedding, p.slug,
                       ql.user_role, ql.abstained, ql.feedback, ql.created_at
                FROM query_logs ql
                JOIN projects p ON p.id = ql.project_id
                WHERE {where_sql}
                ORDER BY ql.created_at DESC
                LIMIT %(max_rows)s
                """
            ),
            params,
        )
        raw_rows = await cur.fetchall()

    cluster_inputs: list[QuestionRowForCluster] = []
    for r in raw_rows:
        emb_raw: Any = r[2]
        emb_arr: NDArray[np.float32] | None = None
        if emb_raw is not None:
            raw_vals: Any = emb_raw.to_numpy() if hasattr(emb_raw, "to_numpy") else emb_raw
            emb_arr = cast(NDArray[np.float32], np.asarray(raw_vals, dtype=np.float32))
        cluster_inputs.append(
            QuestionRowForCluster(
                query_id=int(r[0]),
                question=str(r[1]),
                embedding=emb_arr,
                project_slug=str(r[3]),
                user_role=str(r[4]),
                abstained=bool(r[5]),
                feedback=int(r[6]) if r[6] is not None else None,
                created_at=r[7],
            )
        )
    return segment_questions(cluster_inputs, sort_by=sort_by)


async def fetch_timeseries_async(
    conn: psycopg.AsyncConnection[Any],
    filters: AnalyticsFilters,
) -> list[dict[str, Any]]:
    """Série temporal agrupada por dia, semana ou mês."""
    where_sql, params = _build_analytics_where(filters)
    gran = filters.granularity if filters.granularity in ("day", "week", "month") else "day"
    params["gran"] = gran
    async with conn.cursor() as cur:
        await cur.execute(
            trusted_sql(
                f"""
                SELECT date_trunc(%(gran)s, ql.created_at) AS bucket,
                       COUNT(*) AS total,
                       COUNT(*) FILTER (WHERE ql.abstained) AS abstained,
                       COUNT(*) FILTER (WHERE ql.error_code IS NOT NULL) AS errors,
                       percentile_cont(0.5) WITHIN GROUP (ORDER BY ql.total_ms)
                         FILTER (WHERE ql.total_ms IS NOT NULL) AS p50_total_ms
                FROM query_logs ql
                JOIN projects p ON p.id = ql.project_id
                WHERE {where_sql}
                GROUP BY bucket
                ORDER BY bucket ASC
                """
            ),
            params,
        )
        rows = await cur.fetchall()
    return [
        {
            "bucket": r[0].isoformat() if hasattr(r[0], "isoformat") else str(r[0]),
            "total": int(r[1]),
            "abstained": int(r[2]),
            "errors": int(r[3]),
            "p50_total_ms": int(round(float(r[4]))) if r[4] is not None else None,
        }
        for r in rows
    ]


async def fetch_top_documents_async(
    conn: psycopg.AsyncConnection[Any],
    filters: AnalyticsFilters,
    *,
    limit: int = 15,
) -> list[dict[str, Any]]:
    """Ranking de documentos mais citados nas respostas do período."""
    where_sql, params = _build_analytics_where(filters)
    params["limit"] = limit
    async with conn.cursor() as cur:
        await cur.execute(
            trusted_sql(
                f"""
                SELECT d.doc_key, d.title, d.visibility, p.slug, COUNT(*) AS citations
                FROM query_logs ql
                JOIN projects p ON p.id = ql.project_id
                CROSS JOIN LATERAL unnest(ql.cited_doc_ids) AS c_doc_id
                JOIN documents d ON d.id = c_doc_id
                WHERE {where_sql}
                GROUP BY d.id, d.doc_key, d.title, d.visibility, p.slug
                ORDER BY citations DESC
                LIMIT %(limit)s
                """
            ),
            params,
        )
        rows = await cur.fetchall()
    return [
        {
            "doc_key": str(r[0]),
            "title": str(r[1] or r[0]),
            "visibility": str(r[2]),
            "project_slug": str(r[3]),
            "citations": int(r[4]),
        }
        for r in rows
    ]


async def fetch_queries_page_async(
    conn: psycopg.AsyncConnection[Any],
    filters: AnalyticsFilters,
    *,
    limit: int = 25,
    offset: int = 0,
) -> dict[str, Any]:
    """Lista paginada de consultas individuais para drill-down (sem expor dados sensíveis)."""
    where_sql, params = _build_analytics_where(filters)
    params["limit"] = limit
    params["offset"] = offset
    async with conn.cursor() as cur:
        await cur.execute(
            trusted_sql(
                f"""
                SELECT COUNT(*)
                FROM query_logs ql
                JOIN projects p ON p.id = ql.project_id
                WHERE {where_sql}
                """
            ),
            params,
        )
        cnt_row = await cur.fetchone()
        total = int(cnt_row[0]) if cnt_row else 0

        await cur.execute(
            trusted_sql(
                f"""
                SELECT ql.id, ql.created_at, p.slug, ql.user_role, ql.prompt_profile,
                       ql.question, ql.provider, ql.model, ql.ttft_ms, ql.total_ms,
                       ql.abstained, ql.error_code, ql.feedback, ql.feedback_comment
                FROM query_logs ql
                JOIN projects p ON p.id = ql.project_id
                WHERE {where_sql}
                ORDER BY ql.created_at DESC
                LIMIT %(limit)s OFFSET %(offset)s
                """
            ),
            params,
        )
        rows = await cur.fetchall()

    items = [
        {
            "id": int(r[0]),
            "created_at": r[1].isoformat() if hasattr(r[1], "isoformat") else str(r[1]),
            "project_slug": str(r[2]),
            "user_role": str(r[3]),
            "prompt_profile": str(r[4]),
            "question": str(r[5]),
            "provider": str(r[6]) if r[6] is not None else None,
            "model": str(r[7]) if r[7] is not None else None,
            "ttft_ms": int(r[8]) if r[8] is not None else None,
            "total_ms": int(r[9]) if r[9] is not None else None,
            "abstained": bool(r[10]),
            "error_code": str(r[11]) if r[11] is not None else None,
            "feedback": int(r[12]) if r[12] is not None else None,
            "feedback_comment": str(r[13]) if r[13] is not None else None,
        }
        for r in rows
    ]
    return {"total": total, "items": items}


async def export_eval_yaml_async(
    conn: psycopg.AsyncConnection[Any],
    filters: AnalyticsFilters,
    *,
    limit: int = 100,
) -> str:
    """Exporta perguntas filtradas em formato YAML compatível com questions.yaml (sem PII)."""
    page = await fetch_queries_page_async(conn, filters, limit=limit, offset=0)
    exported: list[dict[str, Any]] = []
    seen_q: set[str] = set()
    for idx, item in enumerate(page["items"], start=1):
        norm = " ".join(str(item["question"]).lower().split())
        if norm in seen_q:
            continue
        seen_q.add(norm)
        exported.append(
            {
                "id": f"prod_{item['id']}_{idx:03d}",
                "project": item["project_slug"],
                "question": item["question"],
                "profile": item["prompt_profile"],
                "type": "sem_resposta" if item["abstained"] else "factual",
                "difficulty": "medium",
                "expected": {"sources": []},
                "reference_answer": "",
            }
        )
    dumped: str = yaml.safe_dump(  # type: ignore[reportUnknownMemberType]
        exported,
        allow_unicode=True,
        sort_keys=False,
    )
    return dumped
