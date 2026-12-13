"""Pós-processamento da resposta gerada: validação de citações, abstenção, Mermaid e imagens."""

from collections.abc import Sequence
from dataclasses import dataclass, field
import re
from urllib.parse import quote

from rag._typing import as_obj_list, as_str_dict
from rag.prompt import ABSTENTION_PHRASE
from rag.store import RetrievedChunk, Visibility

_CITATION_RE = re.compile(r"\[(\d+)\]")


def _empty_images() -> list["SourceImageRef"]:
    return []


def _empty_diagrams() -> list["DiagramItem"]:
    return []


@dataclass(slots=True)
class SourceImageRef:
    """Imagem extraída associada a um trecho citado."""

    url: str
    alt: str


@dataclass(slots=True)
class SourceItem:
    """Metadado de fonte enviado ao cliente antes e depois do stream."""

    n: int
    chunk_id: int
    doc_id: int
    title: str
    doc: str
    source_type: str
    visibility: Visibility
    snippet: str
    score: float
    cosine_sim: float
    images: list[SourceImageRef] = field(default_factory=_empty_images)


@dataclass(slots=True)
class DiagramItem:
    """Diagrama Mermaid original anexado quando um chunk mermaid é citado."""

    chunk_id: int
    title: str
    mermaid: str


@dataclass(slots=True)
class ProcessedAnswer:
    """Resultado consolidado e validado da resposta RAG."""

    text: str
    used_numbers: list[int]
    used_chunk_ids: list[int]
    used_doc_ids: list[int]
    abstained: bool
    short_circuited: bool = False
    diagrams: list[DiagramItem] = field(default_factory=_empty_diagrams)


def format_sources(
    chunks: Sequence[RetrievedChunk],
    *,
    project_slug: str,
    snippet_chars: int = 240,
) -> list[SourceItem]:
    """Converte chunks recuperados em objetos SourceItem prontos para serialização na API/CLI."""
    sources: list[SourceItem] = []
    for idx, ch in enumerate(chunks, start=1):
        title = f"{ch.doc_title} > {ch.heading_path}" if ch.heading_path else ch.doc_title
        clean_txt = " ".join(ch.content.split())
        snippet = (
            clean_txt[:snippet_chars].rstrip() + "…"
            if len(clean_txt) > snippet_chars
            else clean_txt
        )
        imgs: list[SourceImageRef] = []
        for raw_im in as_obj_list(ch.metadata.get("images")):
            im = as_str_dict(raw_im)
            rel_val = str(im.get("rel_path") or "").lstrip("/")
            if rel_val:
                encoded_rel = "/".join(quote(seg, safe="") for seg in rel_val.split("/"))
                imgs.append(
                    SourceImageRef(
                        url=f"/api/media/{quote(project_slug, safe='')}/{encoded_rel}",
                        alt=str(im.get("alt") or "Imagem da documentação"),
                    )
                )
        sources.append(
            SourceItem(
                n=idx,
                chunk_id=ch.id,
                doc_id=ch.document_id,
                title=title,
                doc=ch.doc_key,
                source_type=ch.source_type,
                visibility=ch.visibility,
                snippet=snippet,
                score=round(ch.score, 5),
                cosine_sim=round(ch.cosine_sim, 4),
                images=imgs,
            )
        )
    return sources


def make_short_circuit_answer() -> ProcessedAnswer:
    """Constrói resposta imediata de abstenção sem invocar o LLM."""
    return ProcessedAnswer(
        text=ABSTENTION_PHRASE,
        used_numbers=[],
        used_chunk_ids=[],
        used_doc_ids=[],
        abstained=True,
        short_circuited=True,
        diagrams=[],
    )


def postprocess_answer(
    raw_text: str,
    included_chunks: Sequence[RetrievedChunk],
) -> ProcessedAnswer:
    """Valida marcadores [n], remove citações inválidas, detecta abstenção e extrai Mermaid."""
    max_n = len(included_chunks)
    used_set: set[int] = set()
    used_ordered: list[int] = []

    def _validate_marker(match: re.Match[str]) -> str:
        num = int(match.group(1))
        if 1 <= num <= max_n:
            if num not in used_set:
                used_set.add(num)
                used_ordered.append(num)
            return f"[{num}]"
        return ""

    cleaned = _CITATION_RE.sub(_validate_marker, raw_text).strip()
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)

    norm_lower = cleaned.lower()
    abstained = (
        not cleaned
        or ABSTENTION_PHRASE.lower().rstrip(".") in norm_lower
        or "não encontrei essa informação na documentação" in norm_lower
        or "nao encontrei essa informacao na documentacao" in norm_lower
    )

    if abstained:
        return ProcessedAnswer(
            text=ABSTENTION_PHRASE if not cleaned else cleaned,
            used_numbers=[],
            used_chunk_ids=[],
            used_doc_ids=[],
            abstained=True,
            short_circuited=False,
            diagrams=[],
        )

    used_chunk_ids: list[int] = []
    used_doc_ids: list[int] = []
    diagrams: list[DiagramItem] = []

    for n in used_ordered:
        ch = included_chunks[n - 1]
        used_chunk_ids.append(ch.id)
        if ch.document_id not in used_doc_ids:
            used_doc_ids.append(ch.document_id)
        if ch.source_type == "mermaid" and ch.metadata.get("raw"):
            title = f"{ch.doc_title} > {ch.heading_path}" if ch.heading_path else ch.doc_title
            diagrams.append(
                DiagramItem(
                    chunk_id=ch.id,
                    title=title,
                    mermaid=str(ch.metadata["raw"]),
                )
            )

    return ProcessedAnswer(
        text=cleaned,
        used_numbers=used_ordered,
        used_chunk_ids=used_chunk_ids,
        used_doc_ids=used_doc_ids,
        abstained=False,
        short_circuited=False,
        diagrams=diagrams,
    )
