"""Testes de visibilidade por padrão de caminho (internal_path_patterns) no manifest.yaml."""

from pathlib import Path

from rag.ingest.pipeline import build_inventory


def test_internal_path_patterns_classify_docs(tmp_path: Path) -> None:
    """Arquivos que casam com internal_path_patterns recebem visibility='internal'."""
    (tmp_path / "md" / "manual-usuario").mkdir(parents=True)
    (tmp_path / "md" / "specs" / "telas-e-controles").mkdir(parents=True)
    (tmp_path / "md" / "context").mkdir(parents=True)

    (tmp_path / "md" / "manual-usuario" / "guia.md").write_text(
        "# Guia do Usuário\n\nConteúdo público.",
        encoding="utf-8",
    )
    (tmp_path / "md" / "specs" / "telas-e-controles" / "formulario.md").write_text(
        "# Formulário\n\nDetalhes internos do código.",
        encoding="utf-8",
    )
    (tmp_path / "md" / "context" / "arquitetura.md").write_text(
        "# Arquitetura\n\nContexto interno.",
        encoding="utf-8",
    )
    (tmp_path / "manifest.yaml").write_text(
        """
project:
  slug: demo
  name: "Demo"
  default_visibility: public
  internal_path_patterns:
    - "^md/specs/"
    - "^md/context/"

documents:
  - id: arquitetura-publica
    canonical: md/context/arquitetura.md
    visibility: public
""".strip()
        + "\n",
        encoding="utf-8",
    )

    manifest, items = build_inventory(tmp_path, "demo")
    assert manifest.internal_path_patterns == ["^md/specs/", "^md/context/"]

    by_path = {item.rel_path: item.visibility for item in items}
    assert by_path["md/manual-usuario/guia.md"] == "public"
    assert by_path["md/specs/telas-e-controles/formulario.md"] == "internal"
    # Entrada explícita com visibility: public prevalece sobre internal_path_patterns
    assert by_path["md/context/arquitetura.md"] == "public"
