"""Avaliação quantitativa de recuperação e calibração do short-circuit (Etapa 04 - Seção C)."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import psycopg
import yaml

from rag._typing import as_obj_list, as_str_dict, empty_str_list
from rag.embeddings import OllamaEmbedder
from rag.store import (
    PromptProfile,
    RetrievedChunk,
    SearchFilters,
    SearchMode,
    Visibility,
    default_rrf_weights,
    search_hybrid,
    search_lexical,
    search_vector,
    should_short_circuit,
)


def _empty_expected() -> list["ExpectedSource"]:
    return []


@dataclass(slots=True)
class ExpectedSource:
    """Fonte esperada por documento e prefixo de heading."""

    doc: str
    section_prefix: str = ""


@dataclass(slots=True)
class EvalQuestion:
    """Pergunta do conjunto de avaliação (questions.yaml)."""

    qid: str
    question: str
    profile: PromptProfile
    qtype: str
    difficulty: str
    expected_sources: list[ExpectedSource] = field(default_factory=_empty_expected)
    reference_answer: str = ""
    blind_test: bool = False


@dataclass(slots=True)
class ModeEvalMetrics:
    """Métricas consolidadas para um modo de busca (vector, lexical, hybrid)."""

    mode: SearchMode
    answerable_count: int = 0
    unanswerable_count: int = 0
    recall_at_1: float = 0.0
    recall_at_3: float = 0.0
    recall_at_5: float = 0.0
    recall_at_10: float = 0.0
    mrr: float = 0.0
    visibility_leak_count: int = 0
    short_circuit_false_drops: int = 0
    short_circuit_true_catches: int = 0
    min_answerable_cosine: float = 1.0
    max_unanswerable_cosine: float = 0.0
    failures: list[str] = field(default_factory=empty_str_list)


def load_eval_questions(yaml_path: Path, *, include_blind: bool = False) -> list[EvalQuestion]:
    """Carrega perguntas de avaliação de questions.yaml."""
    loaded: Any = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
    raw_items = as_obj_list(loaded)
    questions: list[EvalQuestion] = []
    for raw_item in raw_items:
        item = as_str_dict(raw_item)
        blind = bool(item.get("blind", False))
        if blind and not include_blind:
            continue
        prof_str = str(item.get("profile") or "cliente").lower()
        profile: PromptProfile = "suporte" if prof_str == "suporte" else "cliente"
        expected_dict = as_str_dict(item.get("expected"))
        exp_raw = as_obj_list(expected_dict.get("sources"))
        sources: list[ExpectedSource] = []
        for raw_s in exp_raw:
            s_dict = as_str_dict(raw_s)
            sources.append(
                ExpectedSource(
                    doc=str(s_dict["doc"]),
                    section_prefix=str(s_dict.get("section_prefix") or ""),
                )
            )
        questions.append(
            EvalQuestion(
                qid=str(item["id"]),
                question=str(item["question"]),
                profile=profile,
                qtype=str(item.get("type") or "factual"),
                difficulty=str(item.get("difficulty") or "medium"),
                expected_sources=sources,
                reference_answer=str(item.get("reference_answer") or ""),
                blind_test=blind,
            )
        )
    return questions


def _matches_expected(chunk: RetrievedChunk, expected: Sequence[ExpectedSource]) -> bool:
    for exp in expected:
        if chunk.doc_key != exp.doc:
            continue
        if not exp.section_prefix or chunk.heading_path.startswith(exp.section_prefix):
            return True
    return False


def evaluate_retrieval(
    conn: psycopg.Connection[Any],
    *,
    project_id: int,
    questions: Sequence[EvalQuestion],
    embedder: OllamaEmbedder,
    modes: Sequence[SearchMode] = ("vector", "lexical", "hybrid"),
    candidates: int = 20,
    rrf_k: int = 60,
    max_per_doc: int = 3,
    min_cosine_sim: float = 0.35,
    min_lexical_score: float = 0.05,
) -> dict[SearchMode, ModeEvalMetrics]:
    """Executa conjunto de perguntas e calcula Recall@K, MRR, vazamento e short-circuit."""
    vectors = embedder.embed_texts([q.question for q in questions])
    output: dict[SearchMode, ModeEvalMetrics] = {}

    for mode in modes:
        m = ModeEvalMetrics(mode=mode)
        hits_1 = 0
        hits_3 = 0
        hits_5 = 0
        hits_10 = 0
        rr_sum = 0.0

        for q, qvec in zip(questions, vectors, strict=True):
            allowed: tuple[Visibility, ...] = (
                ("public",) if q.profile == "cliente" else ("public", "internal")
            )
            filters = SearchFilters(project_id=project_id, allowed_visibilities=allowed)
            if mode == "vector":
                res = search_vector(conn, qvec, 10, filters)
            elif mode == "lexical":
                res = search_lexical(conn, q.question, 10, filters)
            else:
                w_sem, w_lex = default_rrf_weights(q.profile)
                res = search_hybrid(
                    conn,
                    q.question,
                    qvec,
                    n=candidates,
                    k=rrf_k,
                    top=10,
                    filters=filters,
                    w_sem=w_sem,
                    w_lex=w_lex,
                    max_per_doc=max_per_doc,
                    expand_neighbors=False,
                )

            if q.profile == "cliente" and any(c.visibility == "internal" for c in res):
                m.visibility_leak_count += 1

            max_cos = max((c.cosine_sim for c in res), default=0.0)
            sc = should_short_circuit(
                res[:5],
                min_cosine_sim=min_cosine_sim,
                min_lexical_score=min_lexical_score,
            )

            is_unanswerable = q.qtype == "sem_resposta" or not q.expected_sources
            if is_unanswerable:
                m.unanswerable_count += 1
                m.max_unanswerable_cosine = max(m.max_unanswerable_cosine, max_cos)
                if sc:
                    m.short_circuit_true_catches += 1
                continue

            m.answerable_count += 1
            m.min_answerable_cosine = min(m.min_answerable_cosine, max_cos)
            if sc:
                m.short_circuit_false_drops += 1

            first_rank: int | None = None
            for idx, ch in enumerate(res[:10], start=1):
                if _matches_expected(ch, q.expected_sources):
                    first_rank = idx
                    break

            if first_rank is not None:
                if first_rank <= 1:
                    hits_1 += 1
                if first_rank <= 3:
                    hits_3 += 1
                if first_rank <= 5:
                    hits_5 += 1
                if first_rank <= 10:
                    hits_10 += 1
                rr_sum += 1.0 / first_rank
            else:
                m.failures.append(f"{q.qid} ({q.profile}): {q.question}")

        if m.answerable_count > 0:
            denom = float(m.answerable_count)
            m.recall_at_1 = hits_1 / denom
            m.recall_at_3 = hits_3 / denom
            m.recall_at_5 = hits_5 / denom
            m.recall_at_10 = hits_10 / denom
            m.mrr = rr_sum / denom
        else:
            m.min_answerable_cosine = 0.0
        output[mode] = m

    return output
