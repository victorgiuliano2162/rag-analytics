"""Diagnóstico estrutural do corpus indexado de um projeto (Etapa 04 - Seção A)."""

import hashlib
import re
from dataclasses import dataclass, field
from statistics import median
from typing import Any

import psycopg

from rag._typing import as_obj_list, as_str_dict, empty_str_int_dict, empty_str_list


@dataclass(slots=True)
class CorpusDiagnostics:
    """Métricas de saúde do índice de documentos e chunks."""

    project_slug: str
    docs_by_type: dict[str, int] = field(default_factory=empty_str_int_dict)
    docs_by_visibility: dict[str, int] = field(default_factory=empty_str_int_dict)
    zero_or_single_chunk_docs: list[str] = field(default_factory=empty_str_list)
    total_chunks: int = 0
    chunks_by_visibility: dict[str, int] = field(default_factory=empty_str_int_dict)
    empty_heading_chunks: int = 0
    min_chars: int = 0
    median_chars: float = 0.0
    p95_chars: int = 0
    max_chars: int = 0
    mermaid_total: int = 0
    mermaid_supported: int = 0
    images_total: int = 0
    images_missing_alt: int = 0
    duplicate_chunk_groups: int = 0


def run_corpus_diagnostics(
    conn: psycopg.Connection[Any],
    *,
    project_id: int,
    project_slug: str,
) -> CorpusDiagnostics:
    """Coleta estatísticas completas do corpus indexado para detectar anomalias."""
    diag = CorpusDiagnostics(project_slug=project_slug)
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT d.doc_key, d.source_type, d.visibility, COUNT(c.id) AS chunk_cnt
            FROM documents d
            LEFT JOIN chunks c ON c.document_id = d.id
            WHERE d.project_id = %s AND d.is_active = true
            GROUP BY d.id, d.doc_key, d.source_type, d.visibility
            ORDER BY d.doc_key
            """,
            (project_id,),
        )
        for doc_key, stype, vis, cnt in cur.fetchall():
            st = str(stype)
            vs = str(vis)
            c_int = int(cnt)
            diag.docs_by_type[st] = diag.docs_by_type.get(st, 0) + 1
            diag.docs_by_visibility[vs] = diag.docs_by_visibility.get(vs, 0) + 1
            if c_int <= 1 and st != "mermaid":
                diag.zero_or_single_chunk_docs.append(f"{doc_key} ({c_int} chunk)")

        cur.execute(
            """
            SELECT c.source_type, c.visibility, c.heading_path, c.content, c.metadata
            FROM chunks c
            JOIN documents d ON d.id = c.document_id
            WHERE d.project_id = %s AND d.is_active = true
            """,
            (project_id,),
        )
        rows = cur.fetchall()

    lengths: list[int] = []
    norm_hashes: dict[str, int] = {}
    seen_images: set[str] = set()

    for stype, vis, hpath, content, meta_raw in rows:
        diag.total_chunks += 1
        vs = str(vis)
        diag.chunks_by_visibility[vs] = diag.chunks_by_visibility.get(vs, 0) + 1
        if not str(hpath).strip():
            diag.empty_heading_chunks += 1
        txt = str(content)
        lengths.append(len(txt))

        norm = re.sub(r"\s+", " ", txt.strip().lower())
        h = hashlib.sha256(norm.encode("utf-8")).hexdigest()
        norm_hashes[h] = norm_hashes.get(h, 0) + 1

        meta = as_str_dict(meta_raw)
        if str(stype) == "mermaid":
            diag.mermaid_total += 1
            if bool(meta.get("supported", True)):
                diag.mermaid_supported += 1

        for raw_img in as_obj_list(meta.get("images")):
            img = as_str_dict(raw_img)
            rel = str(img.get("rel_path") or "")
            if rel and rel not in seen_images:
                seen_images.add(rel)
                diag.images_total += 1
                if bool(img.get("missing_alt", False)):
                    diag.images_missing_alt += 1

    if lengths:
        sorted_len = sorted(lengths)
        diag.min_chars = sorted_len[0]
        diag.median_chars = float(median(sorted_len))
        p95_idx = min(int(len(sorted_len) * 0.95), len(sorted_len) - 1)
        diag.p95_chars = sorted_len[p95_idx]
        diag.max_chars = sorted_len[-1]

    diag.duplicate_chunk_groups = sum(1 for c in norm_hashes.values() if c > 1)
    return diag
