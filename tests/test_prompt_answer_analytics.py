"""Testes unitários de prompts por perfil, citações, keywords e clustering semântico."""

from datetime import UTC, datetime

import numpy as np

from rag.analytics.clustering import QuestionRowForCluster, segment_questions
from rag.analytics.keywords import extract_keywords
from rag.answer import postprocess_answer
from rag.prompt import (
    ABSTENTION_PHRASE,
    build_prompt,
    extract_comparison_terms,
    merge_retrieved_chunks,
)
from rag.store import RetrievedChunk, should_short_circuit


def _sample_chunks() -> list[RetrievedChunk]:
    return [
        RetrievedChunk(
            id=10,
            project_id=1,
            document_id=1,
            doc_key="cadastro-cliente",
            doc_title="Cadastro de Cliente",
            ordinal=0,
            heading_path="Cadastro > Novo",
            source_type="docx",
            visibility="public",
            content="Acesse Menu Cadastros > Clientes > Novo.",
            score=0.03,
            cosine_sim=0.81,
        ),
        RetrievedChunk(
            id=11,
            project_id=1,
            document_id=2,
            doc_key="fluxo-pagamento",
            doc_title="Fluxo de Pagamento",
            ordinal=0,
            heading_path="Aprovação",
            source_type="mermaid",
            visibility="public",
            content="Fluxo de aprovação.",
            metadata={"raw": "flowchart TD\n  A --> B"},
            score=0.025,
            cosine_sim=0.74,
        ),
    ]


def test_prompts_differ_by_profile() -> None:
    chunks = _sample_chunks()
    p_cli = build_prompt(
        project_name="ERP",
        profile="cliente",
        question="Como cadastrar?",
        chunks=chunks,
    )
    p_sup = build_prompt(
        project_name="ERP",
        profile="suporte",
        question="Qual tabela grava?",
        chunks=chunks,
    )
    assert "NÃO mencione detalhes internos" in p_cli.system
    assert "nomes de jobs/rotinas, nomes de tabelas" in p_sup.system


def test_postprocess_citations_mermaid_and_abstention() -> None:
    chunks = _sample_chunks()
    ans = postprocess_answer(
        "Acesse Cadastros > Clientes [1] e siga o fluxo [2] e inválido [9].",
        chunks,
    )
    assert ans.abstained is False
    assert ans.used_numbers == [1, 2]
    assert "[9]" not in ans.text
    assert len(ans.diagrams) == 1
    assert ans.diagrams[0].chunk_id == 11

    abs_ans = postprocess_answer(ABSTENTION_PHRASE, chunks)
    assert abs_ans.abstained is True
    assert abs_ans.used_numbers == []


def test_short_circuit_gate() -> None:
    low_chunks = [
        RetrievedChunk(
            id=1,
            project_id=1,
            document_id=1,
            doc_key="d",
            doc_title="D",
            ordinal=0,
            heading_path="",
            source_type="md",
            visibility="public",
            content="texto",
            cosine_sim=0.20,
            lexical_score=None,
        )
    ]
    assert should_short_circuit(low_chunks, min_cosine_sim=0.35) is True
    assert should_short_circuit(_sample_chunks(), min_cosine_sim=0.35) is False


def test_keywords_and_semantic_clustering() -> None:
    kws = extract_keywords("Como faço para emitir a 2ª via da NF de faturamento no sistema?")
    assert "emitir" in kws
    assert "nf" in kws
    assert "faturamento" in kws
    assert "como" not in kws
    assert "sistema" not in kws

    now = datetime.now(UTC)
    v_boleto_1 = np.array([1.0, 0.05, 0.0], dtype=np.float32)
    v_boleto_2 = np.array([0.99, 0.08, 0.0], dtype=np.float32)
    v_login = np.array([0.0, 0.0, 1.0], dtype=np.float32)

    rows = [
        QuestionRowForCluster(
            1, "Como emitir segunda via do boleto?", v_boleto_1, "p1", "cliente", False, 1, now
        ),
        QuestionRowForCluster(
            2, "Onde gero a 2ª via de cobrança?", v_boleto_2, "p1", "cliente", False, None, now
        ),
        QuestionRowForCluster(
            3, "Erro ao resetar senha de acesso", v_login, "p1", "suporte", True, -1, now
        ),
    ]
    segs = segment_questions(rows, similarity_threshold=0.85, sort_by="volume")
    assert len(segs) == 2
    assert segs[0].count == 2
    assert segs[1].count == 1


def test_extract_comparison_terms_and_merge_chunks() -> None:
    assert extract_comparison_terms("qual a diferença entre um membro e um agente de projeto?") == [
        "membro",
        "agente de projeto",
    ]
    assert extract_comparison_terms("Qual a diferenca entre um membro e um agente em um projeto?") == [
        "membro",
        "agente",
    ]
    assert extract_comparison_terms("OMNI vs Ligo CRM?") == ["OMNI", "Ligo CRM"]
    assert extract_comparison_terms("Como cadastrar um novo usuário?") == []

    c1, c2 = _sample_chunks()
    c3 = RetrievedChunk(
        id=12,
        project_id=1,
        document_id=3,
        doc_key="membros",
        doc_title="Membros",
        ordinal=0,
        heading_path="Membros",
        source_type="md",
        visibility="public",
        content="Membro define permissão.",
        cosine_sim=0.72,
    )
    merged = merge_retrieved_chunks([[c1, c2], [c3, c1]], limit=3)
    assert [c.id for c in merged] == [10, 12, 11]
