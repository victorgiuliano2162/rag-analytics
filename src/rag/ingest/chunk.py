"""Fatiamento estrutural de Markdown por headings, tabelas, Mermaid e visibilidade."""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from markdown_it import MarkdownIt

from rag._typing import empty_str_dict
from rag.ingest.convert import ExtractedImage
from rag.ingest.mermaid import describe_mermaid
from rag.store import Visibility

_IMG_REF_COMMENT_RE = re.compile(r"<!--\s*img_ref:([^>]+?)\s*-->")
_VISIBILITY_COMMENT_RE = re.compile(r"<!--\s*visibility:\s*(internal|public)\s*-->", re.IGNORECASE)
_TABLE_SEP_RE = re.compile(r"^\s*\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?\s*$")


@dataclass(slots=True)
class ChunkDraft:
    """Chunk preparado antes da geração de embeddings."""

    doc_title: str
    heading_path: str
    source_type: str
    visibility: Visibility
    content: str
    metadata: dict[str, Any] = field(default_factory=empty_str_dict)

    def embed_input(self) -> str:
        """Texto enriquecido enviado ao modelo de embeddings (título + heading + conteúdo)."""
        header = f"[{self.doc_title}]"
        if self.heading_path:
            header = f"{header} {self.heading_path}"
        return f"{header}\n{self.content}"


@dataclass(slots=True)
class _SectionUnit:
    kind: str  # paragraph | code | mermaid | table | list
    text: str
    heading_path: str
    visibility: Visibility
    fence_info: str = ""


def chunk_markdown(
    markdown_text: str,
    *,
    doc_title: str,
    source_type: str,
    doc_visibility: Visibility = "public",
    internal_heading_patterns: Sequence[str] = (),
    extracted_images: Sequence[ExtractedImage] = (),
    max_chars: int = 1500,
    min_chars: int = 200,
) -> list[ChunkDraft]:
    """Fatia documento Markdown preservando headings, tabelas, blocos de código e visibilidade."""
    compiled_patterns = [re.compile(pat) for pat in internal_heading_patterns]
    image_lookup: dict[str, ExtractedImage] = {img.rel_path: img for img in extracted_images}

    units = _parse_units(
        markdown_text,
        doc_visibility=doc_visibility,
        internal_patterns=compiled_patterns,
    )

    raw_drafts: list[ChunkDraft] = []
    buffer_texts: list[str] = []
    buffer_len = 0
    buf_heading = ""
    buf_vis: Visibility = doc_visibility

    def flush_buffer() -> None:
        nonlocal buffer_texts, buffer_len
        if not buffer_texts:
            return
        joined = "\n\n".join(buffer_texts).strip()
        buffer_texts = []
        buffer_len = 0
        if not joined:
            return
        clean_text, imgs = _extract_chunk_images(joined, image_lookup)
        if not clean_text:
            return
        meta: dict[str, Any] = {}
        if imgs:
            meta["images"] = imgs
        raw_drafts.append(
            ChunkDraft(
                doc_title=doc_title,
                heading_path=buf_heading,
                source_type=source_type,
                visibility=buf_vis,
                content=clean_text,
                metadata=meta,
            )
        )

    for unit in units:
        if unit.heading_path != buf_heading or unit.visibility != buf_vis:
            flush_buffer()
            buf_heading = unit.heading_path
            buf_vis = unit.visibility

        if unit.kind == "mermaid":
            flush_buffer()
            title_hint = unit.heading_path.split(" > ")[-1] if unit.heading_path else doc_title
            desc = describe_mermaid(unit.text, title_hint=title_hint)
            raw_drafts.append(
                ChunkDraft(
                    doc_title=doc_title,
                    heading_path=unit.heading_path,
                    source_type="mermaid",
                    visibility=unit.visibility,
                    content=desc.description,
                    metadata={
                        "raw": desc.raw,
                        "diagram_type": desc.diagram_type,
                        "supported": desc.supported,
                    },
                )
            )
            continue

        if unit.kind == "table" and len(unit.text) > max_chars:
            flush_buffer()
            for part in _split_markdown_table(unit.text, max_chars=max_chars):
                clean_text, imgs = _extract_chunk_images(part, image_lookup)
                meta = {"images": imgs} if imgs else {}
                raw_drafts.append(
                    ChunkDraft(
                        doc_title=doc_title,
                        heading_path=unit.heading_path,
                        source_type=source_type,
                        visibility=unit.visibility,
                        content=clean_text,
                        metadata=meta,
                    )
                )
            continue

        pieces = (
            _split_oversized_text(unit.text, max_chars=max_chars)
            if len(unit.text) > max_chars and unit.kind != "code"
            else [unit.text]
        )
        for piece in pieces:
            projected = buffer_len + len(piece) + (2 if buffer_texts else 0)
            if buffer_texts and projected > max_chars:
                flush_buffer()
            buffer_texts.append(piece)
            buffer_len += len(piece) + (2 if len(buffer_texts) > 1 else 0)

    flush_buffer()
    return _merge_tiny_chunks(raw_drafts, min_chars=min_chars, max_chars=max_chars)


def _parse_units(
    markdown_text: str,
    *,
    doc_visibility: Visibility,
    internal_patterns: Sequence[re.Pattern[str]],
) -> list[_SectionUnit]:
    """Usa markdown-it-py para extrair blocos de primeiro nível com pilha de headings."""
    md = MarkdownIt("commonmark").enable("table")
    lines = markdown_text.splitlines()
    tokens = md.parse(markdown_text)

    heading_stack: list[tuple[int, str]] = []
    comment_override: tuple[int, Visibility] | None = None
    units: list[_SectionUnit] = []

    def current_heading_path() -> str:
        return " > ".join(title for _, title in heading_stack)

    def current_visibility() -> Visibility:
        if doc_visibility == "internal":
            return "internal"
        if comment_override is not None and comment_override[1] == "internal":
            return "internal"
        path_txt = current_heading_path()
        for _, title in heading_stack:
            if any(p.search(title) for p in internal_patterns):
                return "internal"
        if path_txt and any(p.search(path_txt) for p in internal_patterns):
            return "internal"
        return "public"

    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.type == "heading_open":
            level = int(tok.tag[1])
            inline_tok = tokens[i + 1] if i + 1 < len(tokens) else None
            title = inline_tok.content.strip() if inline_tok else ""
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            if comment_override is not None and level <= comment_override[0]:
                comment_override = None
            if title:
                heading_stack.append((level, title))
            i += 3
            continue

        if tok.type == "html_block" and tok.map:
            block_txt = "\n".join(lines[tok.map[0] : tok.map[1]]).strip()
            vm = _VISIBILITY_COMMENT_RE.search(block_txt)
            if vm:
                vis_val: Visibility = "internal" if vm.group(1).lower() == "internal" else "public"
                cur_lvl = heading_stack[-1][0] if heading_stack else 0
                comment_override = (cur_lvl, vis_val)
                i += 1
                continue

        if tok.type in {"fence", "code_block"}:
            info = (tok.info or "").strip().lower()
            code_content = tok.content.rstrip("\n")
            if info.startswith("mermaid"):
                units.append(
                    _SectionUnit(
                        kind="mermaid",
                        text=code_content,
                        heading_path=current_heading_path(),
                        visibility=current_visibility(),
                        fence_info="mermaid",
                    )
                )
            else:
                fenced = f"```{tok.info.strip()}\n{code_content}\n```"
                units.append(
                    _SectionUnit(
                        kind="code",
                        text=fenced,
                        heading_path=current_heading_path(),
                        visibility=current_visibility(),
                        fence_info=info,
                    )
                )
            i += 1
            continue

        if tok.level == 0 and tok.map and tok.type.endswith("_open"):
            start_line, end_line = tok.map
            raw_block = "\n".join(lines[start_line:end_line]).strip()
            close_type = tok.type.replace("_open", "_close")
            depth = 1
            j = i + 1
            while j < len(tokens) and depth > 0:
                if tokens[j].type == tok.type:
                    depth += 1
                elif tokens[j].type == close_type:
                    depth -= 1
                j += 1
            kind = "paragraph"
            if tok.type == "table_open":
                kind = "table"
            elif tok.type in {"bullet_list_open", "ordered_list_open"}:
                kind = "list"
            if raw_block:
                units.append(
                    _SectionUnit(
                        kind=kind,
                        text=raw_block,
                        heading_path=current_heading_path(),
                        visibility=current_visibility(),
                    )
                )
            i = j
            continue

        i += 1

    return units


def _split_markdown_table(table_md: str, *, max_chars: int) -> list[str]:
    """Divide tabela grande em grupos de linhas repetindo cabeçalho e linha separadora."""
    rows = [ln for ln in table_md.splitlines() if ln.strip()]
    if len(rows) <= 3:
        return [table_md]
    if _TABLE_SEP_RE.match(rows[1]):
        header_lines = rows[:2]
        body_lines = rows[2:]
    else:
        header_lines = rows[:1]
        body_lines = rows[1:]

    header_block = "\n".join(header_lines)
    chunks: list[str] = []
    cur_rows: list[str] = []
    cur_len = len(header_block)

    for row in body_lines:
        if cur_rows and cur_len + 1 + len(row) > max_chars:
            chunks.append(header_block + "\n" + "\n".join(cur_rows))
            cur_rows = []
            cur_len = len(header_block)
        cur_rows.append(row)
        cur_len += 1 + len(row)
    if cur_rows:
        chunks.append(header_block + "\n" + "\n".join(cur_rows))
    return chunks


def _split_oversized_text(text: str, *, max_chars: int) -> list[str]:
    """Divide parágrafo ou lista longa por quebras de linha ou sentenças."""
    lines = text.splitlines()
    if len(lines) > 1:
        parts: list[str] = []
        cur: list[str] = []
        cur_len = 0
        for ln in lines:
            if len(ln) > max_chars:
                if cur:
                    parts.append("\n".join(cur))
                    cur = []
                    cur_len = 0
                parts.extend(_split_by_sentences(ln, max_chars=max_chars))
                continue
            if cur and cur_len + 1 + len(ln) > max_chars:
                parts.append("\n".join(cur))
                cur = []
                cur_len = 0
            cur.append(ln)
            cur_len += len(ln) + 1
        if cur:
            parts.append("\n".join(cur))
        return parts
    return _split_by_sentences(text, max_chars=max_chars)


def _split_by_sentences(text: str, *, max_chars: int) -> list[str]:
    sentences = re.split(r"(?<=[.!?])\s+", text)
    parts: list[str] = []
    cur = ""
    for sent in sentences:
        if not sent:
            continue
        if len(sent) > max_chars:
            if cur:
                parts.append(cur)
                cur = ""
            for start in range(0, len(sent), max_chars):
                parts.append(sent[start : start + max_chars].strip())
            continue
        candidate = f"{cur} {sent}".strip() if cur else sent
        if len(candidate) <= max_chars:
            cur = candidate
        else:
            if cur:
                parts.append(cur)
            cur = sent
    if cur:
        parts.append(cur)
    return parts


def _extract_chunk_images(
    text: str,
    lookup: dict[str, ExtractedImage],
) -> tuple[str, list[dict[str, Any]]]:
    found: list[dict[str, Any]] = []
    seen: set[str] = set()
    for m in _IMG_REF_COMMENT_RE.finditer(text):
        rel = m.group(1).strip()
        if rel in seen:
            continue
        seen.add(rel)
        img = lookup.get(rel)
        found.append(
            {
                "rel_path": rel,
                "alt": img.alt if img else "",
                "missing_alt": img.missing_alt if img else True,
            }
        )
    cleaned = _IMG_REF_COMMENT_RE.sub("", text)
    cleaned = _VISIBILITY_COMMENT_RE.sub("", cleaned).strip()
    return cleaned, found


def _merge_tiny_chunks(
    drafts: list[ChunkDraft],
    *,
    min_chars: int,
    max_chars: int,
) -> list[ChunkDraft]:
    """Funde chunks muito pequenos apenas com vizinho da mesma seção e mesma visibilidade."""
    if len(drafts) <= 1:
        return drafts
    merged: list[ChunkDraft] = []
    for draft in drafts:
        if (
            merged
            and draft.source_type != "mermaid"
            and merged[-1].source_type != "mermaid"
            and merged[-1].heading_path == draft.heading_path
            and merged[-1].visibility == draft.visibility
            and (len(merged[-1].content) < min_chars or len(draft.content) < min_chars)
            and len(merged[-1].content) + 2 + len(draft.content) <= max_chars
        ):
            prev = merged[-1]
            prev.content = f"{prev.content}\n\n{draft.content}"
            prev_imgs = list(prev.metadata.get("images", []))
            for img in draft.metadata.get("images", []):
                if img not in prev_imgs:
                    prev_imgs.append(img)
            if prev_imgs:
                prev.metadata["images"] = prev_imgs
        else:
            merged.append(draft)
    return merged
