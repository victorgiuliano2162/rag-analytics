"""Testes unitários de chunking, visibilidade por heading, Mermaid e proteção de LocalSource."""

from pathlib import Path

import pytest

from rag.ingest.chunk import chunk_markdown
from rag.ingest.mermaid import describe_mermaid
from rag.ingest.sources import LocalSource, SourceSecurityError


def test_chunk_markdown_respects_internal_heading_patterns_and_no_cross_merge() -> None:
    md = """# Manual de Clientes

## Novo Cadastro
Acesse o menu Cadastros > Clientes > Novo e preencha Nome, CPF e E-mail do cliente para concluir.

## Detalhes Técnicos e Banco
Os registros são gravados na tabela `customers` e processados pelo job `sync_crm_nightly`.

### Índices Internos
Índice único em `customers(cpf_normalized)`.

## Consulta de Clientes
Para pesquisar, acesse Cadastros > Clientes > Pesquisar.
"""
    chunks = chunk_markdown(
        md,
        doc_title="Cadastro de Clientes",
        source_type="md",
        doc_visibility="public",
        internal_heading_patterns=[r"(?i)detalhes t[eé]cnicos", r"(?i)tabelas?"],
        min_chars=150,
    )
    public_chunks = [c for c in chunks if c.visibility == "public"]
    internal_chunks = [c for c in chunks if c.visibility == "internal"]

    assert len(public_chunks) >= 2
    assert len(internal_chunks) >= 1
    assert all("sync_crm_nightly" not in c.content for c in public_chunks)
    assert any("sync_crm_nightly" in c.content for c in internal_chunks)
    assert public_chunks[0].embed_input().startswith("[Cadastro de Clientes]")


def test_chunk_markdown_splits_large_table_repeating_header() -> None:
    header = "| Campo | Obrigatório | Regra |\n|---|---|---|"
    rows = [
        f"| Campo_{i:02d} | Sim | Regra detalhada de validação número {i:02d} no formulário |"
        for i in range(25)
    ]
    md = f"# Campos\n\n{header}\n" + "\n".join(rows)
    chunks = chunk_markdown(
        md,
        doc_title="Campos",
        source_type="md",
        max_chars=450,
    )
    assert len(chunks) >= 3
    for ch in chunks:
        assert "| Campo | Obrigatório | Regra |" in ch.content


def test_mermaid_parsers_flowchart_sequence_and_state() -> None:
    flow = """flowchart TD
      A[Usuário envia formulário] --> B{Dados válidos?}
      B -->|Sim| C[Salvar cadastro]
      B -->|Não| D[Exibir erros]
    """
    d_flow = describe_mermaid(flow, title_hint="Cadastro")
    assert d_flow.supported is True
    assert d_flow.diagram_type == "flowchart"
    assert "Dados válidos?” (decisão)" in d_flow.description
    assert "quando “Sim”" in d_flow.description

    seq = """sequenceDiagram
      participant U as Usuário
      participant API as Backend
      U->>API: POST /clientes
      API-->>U: 201 Created
    """
    d_seq = describe_mermaid(seq, title_hint="Criação")
    assert d_seq.supported is True
    assert "Usuário envia “POST /clientes” para Backend" in d_seq.description

    st = """stateDiagram-v2
      [*] --> Pendente
      Pendente --> Aprovado : pagamento_confirmado
    """
    d_st = describe_mermaid(st, title_hint="Pedido")
    assert d_st.supported is True
    assert "pagamento_confirmado" in d_st.description


def test_local_source_blocks_path_traversal(tmp_path: Path) -> None:
    corpus_root = tmp_path / "corpus"
    corpus_root.mkdir()
    (corpus_root / "proj-a").mkdir()

    ok_src = LocalSource(corpus_root=corpus_root, rel_path="proj-a")
    ok, _ = ok_src.test_connection()
    assert ok is True

    with pytest.raises(SourceSecurityError):
        LocalSource(corpus_root=corpus_root, rel_path="../../etc")
