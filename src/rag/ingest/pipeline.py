"""Pipeline completo de inventário e ingestão idempotente por projeto."""

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import psycopg
import yaml

from rag._typing import as_obj_list, as_str_dict, empty_str_list
from rag.embeddings import OllamaEmbedder
from rag.ingest.chunk import ChunkDraft, chunk_markdown
from rag.ingest.convert import ExtractedImage, clean_markdown, convert_docx_to_markdown
from rag.ingest.mermaid import describe_mermaid
from rag.ingest.sources import CorpusSource, LocalSource
from rag.store import Visibility, ensure_project

SUPPORTED_EXTS: dict[str, str] = {
    ".docx": "docx",
    ".md": "md",
    ".mmd": "mermaid",
    ".mermaid": "mermaid",
    ".pdf": "pdf",
}
TYPE_PRIORITY: dict[str, int] = {
    "docx": 1,
    "md": 2,
    "pdf": 3,
    "mermaid": 0,
}


def _empty_manifest_docs() -> list["ManifestDocEntry"]:
    return []


@dataclass(slots=True)
class ManifestDocEntry:
    """Entrada configurada explicitamente em manifest.yaml."""

    doc_key: str
    canonical: str
    title: str = ""
    visibility: Visibility = "public"
    ignore: list[str] = field(default_factory=empty_str_list)


@dataclass(slots=True)
class ProjectManifest:
    """Configuração carregada do manifest.yaml de um projeto."""

    slug: str
    name: str
    description: str = ""
    default_visibility: Visibility = "public"
    internal_heading_patterns: list[str] = field(default_factory=empty_str_list)
    internal_path_patterns: list[str] = field(default_factory=empty_str_list)
    documents: list[ManifestDocEntry] = field(default_factory=_empty_manifest_docs)


@dataclass(slots=True)
class InventoryItem:
    """Item descoberto no inventário do corpus do projeto."""

    doc_key: str
    title: str
    rel_path: str
    abs_path: Path
    source_type: str
    visibility: Visibility
    size_bytes: int
    file_hash: str
    ignored: bool = False
    duplicate_of: str | None = None


@dataclass(slots=True)
class IngestReport:
    """Resumo de execução de rag ingest para um projeto."""

    project_slug: str
    project_id: int
    total_candidates: int = 0
    ingested_docs: int = 0
    skipped_docs: int = 0
    deactivated_docs: int = 0
    total_chunks: int = 0
    mermaid_chunks: int = 0
    unsupported_mermaid: int = 0
    images_total: int = 0
    images_missing_alt: int = 0
    elapsed_s: float = 0.0
    warnings: list[str] = field(default_factory=empty_str_list)


def load_manifest(project_dir: Path, fallback_slug: str) -> ProjectManifest:
    """Lê manifest.yaml do projeto ou gera configuração padrão."""
    manifest_path = project_dir / "manifest.yaml"
    if not manifest_path.exists():
        pretty_name = fallback_slug.replace("-", " ").title()
        return ProjectManifest(slug=fallback_slug, name=pretty_name)

    loaded: Any = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    raw = as_str_dict(loaded)
    proj_raw = as_str_dict(raw.get("project"))
    slug = str(proj_raw.get("slug") or fallback_slug)
    name = str(proj_raw.get("name") or slug.replace("-", " ").title())
    description = str(proj_raw.get("description") or "")
    def_vis_raw = str(proj_raw.get("default_visibility") or "public").lower()
    def_vis: Visibility = "internal" if def_vis_raw == "internal" else "public"
    patterns = [str(p) for p in as_obj_list(proj_raw.get("internal_heading_patterns"))]
    path_patterns = [str(p) for p in as_obj_list(proj_raw.get("internal_path_patterns"))]
    compiled_path_patterns = [re.compile(p) for p in path_patterns]

    entries: list[ManifestDocEntry] = []
    for raw_item in as_obj_list(raw.get("documents")):
        item = as_str_dict(raw_item)
        canonical = str(item["canonical"]).replace("\\", "/")
        raw_vis = item.get("visibility")
        if raw_vis is not None:
            vis_str = str(raw_vis).lower()
            vis: Visibility = "internal" if vis_str == "internal" else "public"
        elif any(pat.search(canonical) for pat in compiled_path_patterns):
            vis = "internal"
        else:
            vis = def_vis
        entries.append(
            ManifestDocEntry(
                doc_key=str(item["id"]),
                canonical=canonical,
                title=str(item.get("title") or ""),
                visibility=vis,
                ignore=[str(ig).replace("\\", "/") for ig in as_obj_list(item.get("ignore"))],
            )
        )
    return ProjectManifest(
        slug=slug,
        name=name,
        description=description,
        default_visibility=def_vis,
        internal_heading_patterns=patterns,
        internal_path_patterns=path_patterns,
        documents=entries,
    )


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def _infer_title(path: Path, doc_key: str) -> str:
    if path.suffix.lower() == ".md":
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            stripped = line.strip()
            if stripped.startswith("# "):
                return stripped[2:].strip()
    return doc_key.replace("-", " ").replace("_", " ").title()


def build_inventory(
    project_dir: Path, fallback_slug: str
) -> tuple[ProjectManifest, list[InventoryItem]]:
    """Lista todos os arquivos do projeto, resolvendo manifesto e duplicatas por prioridade."""
    manifest = load_manifest(project_dir, fallback_slug)
    ignored_paths: set[str] = set()
    canonical_by_path: dict[str, ManifestDocEntry] = {}
    for entry in manifest.documents:
        canonical_by_path[entry.canonical] = entry
        for ig in entry.ignore:
            ignored_paths.add(ig)

    discovered: list[tuple[str, Path, str]] = []
    if project_dir.exists():
        for file_path in sorted(project_dir.rglob("*")):
            if not file_path.is_file():
                continue
            ext = file_path.suffix.lower()
            if ext not in SUPPORTED_EXTS:
                continue
            rel = str(file_path.relative_to(project_dir)).replace("\\", "/")
            discovered.append((rel, file_path, SUPPORTED_EXTS[ext]))

    # Agrupar arquivos não listados no manifesto por stem para detectar duplicatas (docx > md > pdf)
    unlisted_by_stem: dict[str, list[tuple[str, Path, str]]] = {}
    for rel, fpath, stype in discovered:
        if rel in canonical_by_path or rel in ignored_paths or stype == "mermaid":
            continue
        stem = fpath.stem.lower()
        unlisted_by_stem.setdefault(stem, []).append((rel, fpath, stype))

    auto_winners: dict[str, str] = {}
    for _stem, group in unlisted_by_stem.items():
        if len(group) > 1:
            sorted_grp = sorted(group, key=lambda x: TYPE_PRIORITY.get(x[2], 99))
            winner_rel = sorted_grp[0][0]
            for loser_rel, _, _ in sorted_grp[1:]:
                auto_winners[loser_rel] = winner_rel

    compiled_path_patterns = [re.compile(p) for p in manifest.internal_path_patterns]

    items: list[InventoryItem] = []
    for rel, fpath, stype in discovered:
        fhash = _sha256_file(fpath)
        size = fpath.stat().st_size
        inferred_vis: Visibility = (
            "internal"
            if any(pat.search(rel) for pat in compiled_path_patterns)
            else manifest.default_visibility
        )
        if rel in canonical_by_path:
            entry = canonical_by_path[rel]
            title = entry.title or _infer_title(fpath, entry.doc_key)
            items.append(
                InventoryItem(
                    doc_key=entry.doc_key,
                    title=title,
                    rel_path=rel,
                    abs_path=fpath,
                    source_type=stype,
                    visibility=entry.visibility,
                    size_bytes=size,
                    file_hash=fhash,
                )
            )
        elif rel in ignored_paths:
            items.append(
                InventoryItem(
                    doc_key=fpath.stem,
                    title=fpath.stem,
                    rel_path=rel,
                    abs_path=fpath,
                    source_type=stype,
                    visibility=inferred_vis,
                    size_bytes=size,
                    file_hash=fhash,
                    ignored=True,
                    duplicate_of="manifest.ignore",
                )
            )
        elif rel in auto_winners:
            items.append(
                InventoryItem(
                    doc_key=fpath.stem,
                    title=fpath.stem,
                    rel_path=rel,
                    abs_path=fpath,
                    source_type=stype,
                    visibility=inferred_vis,
                    size_bytes=size,
                    file_hash=fhash,
                    ignored=True,
                    duplicate_of=auto_winners[rel],
                )
            )
        else:
            dkey = fpath.stem if stype != "mermaid" else f"mermaid-{fpath.stem}"
            items.append(
                InventoryItem(
                    doc_key=dkey,
                    title=_infer_title(fpath, fpath.stem),
                    rel_path=rel,
                    abs_path=fpath,
                    source_type=stype,
                    visibility=inferred_vis,
                    size_bytes=size,
                    file_hash=fhash,
                )
            )
    return manifest, items


def _effective_content_hash(
    item: InventoryItem,
    internal_patterns: list[str],
) -> str:
    payload = json.dumps(
        {
            "file_hash": item.file_hash,
            "visibility": item.visibility,
            "title": item.title,
            "internal_patterns": internal_patterns,
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def ingest_project(
    conn: psycopg.Connection[Any],
    *,
    project_slug: str,
    corpus_root: Path,
    build_root: Path,
    embedder: OllamaEmbedder,
    source: CorpusSource | None = None,
    force: bool = False,
    max_chars: int = 1500,
) -> IngestReport:
    """Sincroniza a fonte do projeto e indexa documentos novos/alterados de forma idempotente."""
    t0 = time.perf_counter()
    active_source = source or LocalSource(corpus_root=corpus_root, rel_path=project_slug)
    project_build = build_root / project_slug
    synced_dir = active_source.sync(project_build / "source_cache")

    manifest, inv_items = build_inventory(synced_dir, project_slug)
    project = ensure_project(
        conn,
        slug=project_slug,
        name=manifest.name,
        description=manifest.description,
    )
    conn.commit()

    report = IngestReport(project_slug=project_slug, project_id=project.id)
    active_items = [it for it in inv_items if not it.ignored]
    report.total_candidates = len(active_items)

    with conn.cursor() as cur:
        cur.execute(
            "SELECT doc_key, id, content_hash, is_active FROM documents WHERE project_id = %s",
            (project.id,),
        )
        existing_docs: dict[str, tuple[int, str, bool]] = {
            str(r[0]): (int(r[1]), str(r[2]), bool(r[3])) for r in cur.fetchall()
        }

    for item in active_items:
        eff_hash = _effective_content_hash(item, manifest.internal_heading_patterns)
        existing = existing_docs.get(item.doc_key)
        if existing is not None and existing[1] == eff_hash and not force:
            if not existing[2]:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE documents SET is_active = true, deleted_at = NULL WHERE id = %s",
                        (existing[0],),
                    )
                conn.commit()
            report.skipped_docs += 1
            continue

        if item.source_type == "pdf":
            report.warnings.append(f"PDF '{item.rel_path}' ignorado na PoC (prefira .docx ou .md).")
            continue

        drafts, imgs = _prepare_document_chunks(
            item,
            project_build=project_build,
            internal_patterns=manifest.internal_heading_patterns,
            max_chars=max_chars,
        )
        if not drafts:
            report.warnings.append(f"Documento '{item.rel_path}' gerou 0 chunks.")
            continue

        report.images_total += len(imgs)
        report.images_missing_alt += sum(1 for im in imgs if im.missing_alt)

        vectors = embedder.embed_texts([d.embed_input() for d in drafts])

        with conn.cursor() as cur:
            if existing is not None:
                doc_id = existing[0]
                cur.execute(
                    """
                    UPDATE documents
                    SET title = %s,
                        source_path = %s,
                        source_type = %s,
                        visibility = %s,
                        content_hash = %s,
                        is_active = true,
                        deleted_at = NULL,
                        ingested_at = now()
                    WHERE id = %s
                    """,
                    (
                        item.title,
                        item.rel_path,
                        item.source_type,
                        item.visibility,
                        eff_hash,
                        doc_id,
                    ),
                )
                cur.execute("DELETE FROM chunks WHERE document_id = %s", (doc_id,))
            else:
                cur.execute(
                    """
                    INSERT INTO documents (
                      project_id, doc_key, title, source_path,
                      source_type, visibility, content_hash
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (
                        project.id,
                        item.doc_key,
                        item.title,
                        item.rel_path,
                        item.source_type,
                        item.visibility,
                        eff_hash,
                    ),
                )
                row = cur.fetchone()
                assert row is not None
                doc_id = int(row[0])

            for ordinal, (draft, vec) in enumerate(zip(drafts, vectors, strict=True)):
                if draft.source_type == "mermaid":
                    report.mermaid_chunks += 1
                    if not draft.metadata.get("supported", True):
                        report.unsupported_mermaid += 1
                cur.execute(
                    """
                    INSERT INTO chunks (
                      project_id, document_id, ordinal, doc_title, heading_path,
                      source_type, visibility, content, metadata, embedding
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s)
                    """,
                    (
                        project.id,
                        doc_id,
                        ordinal,
                        draft.doc_title,
                        draft.heading_path,
                        draft.source_type,
                        draft.visibility,
                        draft.content,
                        json.dumps(draft.metadata, ensure_ascii=False),
                        vec,
                    ),
                )
        conn.commit()
        report.ingested_docs += 1
        report.total_chunks += len(drafts)

    active_keys = {item.doc_key for item in active_items}
    stale_doc_ids = [
        doc_id
        for doc_key, (doc_id, _h, is_act) in existing_docs.items()
        if is_act and doc_key not in active_keys
    ]
    if stale_doc_ids and (active_items or active_source.kind == "local"):
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE documents
                SET is_active = false,
                    deleted_at = now()
                WHERE id = ANY(%s) AND is_active = true
                """,
                (stale_doc_ids,),
            )
            report.deactivated_docs = cur.rowcount
        conn.commit()

    report.elapsed_s = time.perf_counter() - t0
    return report


def _prepare_document_chunks(
    item: InventoryItem,
    *,
    project_build: Path,
    internal_patterns: list[str],
    max_chars: int,
) -> tuple[list[ChunkDraft], list[ExtractedImage]]:
    if item.source_type == "mermaid":
        raw_code = item.abs_path.read_text(encoding="utf-8")
        desc = describe_mermaid(raw_code, title_hint=item.title)
        draft = ChunkDraft(
            doc_title=item.title,
            heading_path=item.title,
            source_type="mermaid",
            visibility=item.visibility,
            content=desc.description,
            metadata={
                "raw": desc.raw,
                "diagram_type": desc.diagram_type,
                "supported": desc.supported,
            },
        )
        return ([draft], [])

    if item.source_type == "docx":
        converted = convert_docx_to_markdown(
            item.abs_path,
            project_build_dir=project_build,
            doc_key=item.doc_key,
        )
    else:
        raw_md = item.abs_path.read_text(encoding="utf-8")
        converted = clean_markdown(raw_md, media_base=project_build / "media")

    drafts = chunk_markdown(
        converted.markdown,
        doc_title=item.title,
        source_type=item.source_type,
        doc_visibility=item.visibility,
        internal_heading_patterns=internal_patterns,
        extracted_images=converted.images,
        max_chars=max_chars,
    )
    return (drafts, converted.images)
