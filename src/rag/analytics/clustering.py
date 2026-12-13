"""Agrupamento semântico leve em CPU para segmentar principais perguntas recorrentes e lacunas."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

import numpy as np
from numpy.typing import NDArray

from rag._typing import empty_str_int_dict, empty_str_list

SegmentSort = Literal["volume", "abstention", "negative"]


def _empty_samples() -> list["QuestionSample"]:
    return []


def _empty_rows() -> list["QuestionRowForCluster"]:
    return []


@dataclass(slots=True)
class QuestionSample:
    """Exemplo individual dentro de um segmento de perguntas."""

    query_id: int
    question: str
    project_slug: str
    user_role: str
    abstained: bool
    feedback: int | None
    created_at: datetime


@dataclass(slots=True)
class QuestionRowForCluster:
    """Linha de query_logs pronta para agrupamento semântico."""

    query_id: int
    question: str
    embedding: NDArray[np.float32] | None
    project_slug: str
    user_role: str
    abstained: bool
    feedback: int | None
    created_at: datetime


@dataclass(slots=True)
class QuestionSegment:
    """Segmento semântico consolidado para exibição na Dashboard de Analytics."""

    cluster_id: int
    representative_question: str
    count: int
    share_pct: float
    abstention_rate: float
    negative_feedback_rate: float
    positive_feedback_rate: float
    top_projects: list[str] = field(default_factory=empty_str_list)
    role_breakdown: dict[str, int] = field(default_factory=empty_str_int_dict)
    sample_questions: list[QuestionSample] = field(default_factory=_empty_samples)


@dataclass(slots=True)
class _MutableCluster:
    centroid: NDArray[np.float32] | None
    norm_key: str
    members: list[QuestionRowForCluster] = field(default_factory=_empty_rows)


def _normalize_vec(v: NDArray[np.float32]) -> NDArray[np.float32] | None:
    norm = float(np.linalg.norm(v))
    if norm <= 1e-8:
        return None
    return (v / norm).astype(np.float32)


def segment_questions(
    rows: Sequence[QuestionRowForCluster],
    *,
    similarity_threshold: float = 0.82,
    sort_by: SegmentSort = "volume",
    max_clusters: int = 25,
) -> list[QuestionSegment]:
    """Agrupa perguntas semanticamente equivalentes usando similaridade de cosseno."""
    if not rows:
        return []

    clusters: list[_MutableCluster] = []
    vec_clusters_idx: list[int] = []
    centroids_matrix: list[NDArray[np.float32]] = []
    text_fallback_idx: dict[str, int] = {}

    for row in rows:
        unit = _normalize_vec(row.embedding) if row.embedding is not None else None
        if unit is not None:
            matched_c_idx: int | None = None
            if centroids_matrix:
                mat = np.vstack(centroids_matrix)
                sims = mat @ unit
                best_pos = int(np.argmax(sims))
                if float(sims[best_pos]) >= similarity_threshold:
                    matched_c_idx = vec_clusters_idx[best_pos]
                    c = clusters[matched_c_idx]
                    n_prev = float(len(c.members))
                    updated = (
                        _normalize_vec(c.centroid * n_prev + unit)
                        if c.centroid is not None
                        else unit
                    )
                    if updated is not None:
                        c.centroid = updated
                        centroids_matrix[best_pos] = updated
                    c.members.append(row)
            if matched_c_idx is None:
                new_idx = len(clusters)
                clusters.append(_MutableCluster(centroid=unit, norm_key="", members=[row]))
                vec_clusters_idx.append(new_idx)
                centroids_matrix.append(unit)
        else:
            key = " ".join(row.question.lower().split())
            existing_idx = text_fallback_idx.get(key)
            if existing_idx is not None:
                clusters[existing_idx].members.append(row)
            else:
                new_idx = len(clusters)
                clusters.append(_MutableCluster(centroid=None, norm_key=key, members=[row]))
                text_fallback_idx[key] = new_idx

    total_rows = float(len(rows))
    segments: list[QuestionSegment] = []

    for idx, cl in enumerate(clusters, start=1):
        cnt = len(cl.members)
        rep = _pick_representative(cl)
        abstained_cnt = sum(1 for m in cl.members if m.abstained)
        neg_cnt = sum(1 for m in cl.members if m.feedback == -1)
        pos_cnt = sum(1 for m in cl.members if m.feedback == 1)

        proj_counts: dict[str, int] = {}
        role_counts: dict[str, int] = {}
        for m in cl.members:
            proj_counts[m.project_slug] = proj_counts.get(m.project_slug, 0) + 1
            role_counts[m.user_role] = role_counts.get(m.user_role, 0) + 1

        top_projs = [
            slug
            for slug, _ in sorted(proj_counts.items(), key=lambda item: item[1], reverse=True)[:3]
        ]
        samples = [
            QuestionSample(
                query_id=m.query_id,
                question=m.question,
                project_slug=m.project_slug,
                user_role=m.user_role,
                abstained=m.abstained,
                feedback=m.feedback,
                created_at=m.created_at,
            )
            for m in cl.members[:5]
        ]
        segments.append(
            QuestionSegment(
                cluster_id=idx,
                representative_question=rep,
                count=cnt,
                share_pct=round((cnt / total_rows) * 100.0, 1),
                abstention_rate=round((abstained_cnt / float(cnt)) * 100.0, 1),
                negative_feedback_rate=round((neg_cnt / float(cnt)) * 100.0, 1),
                positive_feedback_rate=round((pos_cnt / float(cnt)) * 100.0, 1),
                top_projects=top_projs,
                role_breakdown=role_counts,
                sample_questions=samples,
            )
        )

    if sort_by == "abstention":
        segments.sort(key=lambda s: (s.abstention_rate * s.count, s.count), reverse=True)
    elif sort_by == "negative":
        segments.sort(key=lambda s: (s.negative_feedback_rate * s.count, s.count), reverse=True)
    else:
        segments.sort(key=lambda s: s.count, reverse=True)

    return segments[:max_clusters]


def _pick_representative(cl: _MutableCluster) -> str:
    if len(cl.members) == 1 or cl.centroid is None:
        return cl.members[0].question
    best_q = cl.members[0].question
    best_sim = -1.0
    for m in cl.members:
        if m.embedding is None:
            continue
        u = _normalize_vec(m.embedding)
        if u is None:
            continue
        sim = float(np.dot(cl.centroid, u))
        if sim > best_sim:
            best_sim = sim
            best_q = m.question
    return best_q
