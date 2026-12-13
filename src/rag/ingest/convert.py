"""Conversão e limpeza de documentos (.docx via pandoc e .md nativo) com extração de imagens."""

import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import pypandoc  # type: ignore[import-untyped]

_MD_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_HTML_IMAGE_RE = re.compile(
    r'<img\b[^>]*?\bsrc=["\']([^"\']+)["\'][^>]*?>',
    flags=re.IGNORECASE,
)
_HTML_ALT_RE = re.compile(r'\balt=["\']([^"\']*)["\']', flags=re.IGNORECASE)
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
_TOC_HEADING_RE = re.compile(r"^#{1,3}\s*(sum[aá]rio|[ií]ndice)\s*$", flags=re.IGNORECASE)


def _empty_extracted_images() -> list["ExtractedImage"]:
    return []


@dataclass(slots=True)
class ExtractedImage:
    """Metadado de uma imagem extraída de um documento."""

    rel_path: str
    alt: str
    missing_alt: bool


@dataclass(slots=True)
class ConvertedDocument:
    """Resultado limpo da conversão para markdown."""

    markdown: str
    images: list[ExtractedImage] = field(default_factory=_empty_extracted_images)


def resolve_pandoc_binary() -> str:
    """Encontra o binário do pandoc no PATH ou via pypandoc-binary."""
    sys_pandoc = shutil.which("pandoc")
    if sys_pandoc:
        return sys_pandoc
    bundled = str(pypandoc.get_pandoc_path())
    return bundled


def convert_docx_to_markdown(
    docx_path: Path,
    *,
    project_build_dir: Path,
    doc_key: str,
) -> ConvertedDocument:
    """Converte .docx em GFM markdown, extraindo mídia para build/<slug>/media/<doc_key>/."""
    pandoc_bin = resolve_pandoc_binary()
    safe_id = doc_key.replace("/", "_")
    media_root = project_build_dir / "media" / safe_id
    md_out = project_build_dir / "md" / f"{safe_id}.md"
    media_root.mkdir(parents=True, exist_ok=True)
    md_out.parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        pandoc_bin,
        str(docx_path),
        "-f",
        "docx",
        "-t",
        "gfm",
        "--wrap=none",
        f"--extract-media={media_root}",
        "-o",
        str(md_out),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Pandoc falhou para {docx_path.name}: {proc.stderr.strip()}")

    raw_md = md_out.read_text(encoding="utf-8")
    cleaned = clean_markdown(raw_md, media_base=project_build_dir / "media")
    md_out.write_text(cleaned.markdown, encoding="utf-8")
    return cleaned


def clean_markdown(raw_md: str, *, media_base: Path | None = None) -> ConvertedDocument:
    """Remove sumário automático, normaliza headings e troca imagens por marcadores."""
    lines = raw_md.replace("\r\n", "\n").split("\n")
    filtered_lines = _strip_toc_section(lines)
    normalized_lines = _normalize_heading_levels(filtered_lines)
    joined = "\n".join(normalized_lines)

    images: list[ExtractedImage] = []

    def _to_rel_media(src: str) -> str:
        clean_src = src.strip()
        if media_base is not None:
            try:
                resolved = Path(clean_src).resolve()
                return str(resolved.relative_to(media_base.resolve())).replace("\\", "/")
            except ValueError:
                pass
        return clean_src

    def _replace_md_img(match: re.Match[str]) -> str:
        alt = match.group(1).strip()
        src = _to_rel_media(match.group(2))
        missing = len(alt) == 0
        images.append(ExtractedImage(rel_path=src, alt=alt, missing_alt=missing))
        marker = f"[imagem: {alt}]" if alt else "[imagem da tela]"
        return f"{marker}<!-- img_ref:{src} -->"

    def _replace_html_img(match: re.Match[str]) -> str:
        tag = match.group(0)
        src = _to_rel_media(match.group(1))
        alt_match = _HTML_ALT_RE.search(tag)
        alt = alt_match.group(1).strip() if alt_match else ""
        missing = len(alt) == 0
        images.append(ExtractedImage(rel_path=src, alt=alt, missing_alt=missing))
        marker = f"[imagem: {alt}]" if alt else "[imagem da tela]"
        return f"{marker}<!-- img_ref:{src} -->"

    processed = _MD_IMAGE_RE.sub(_replace_md_img, joined)
    processed = _HTML_IMAGE_RE.sub(_replace_html_img, processed)
    # Remove excesso de linhas em branco consecutivas
    processed = re.sub(r"\n{3,}", "\n\n", processed).strip()
    return ConvertedDocument(markdown=processed, images=images)


def _strip_toc_section(lines: list[str]) -> list[str]:
    """Remove bloco de Sumário/Índice até o próximo heading real."""
    out: list[str] = []
    skipping_toc = False
    for line in lines:
        if _TOC_HEADING_RE.match(line.strip()):
            skipping_toc = True
            continue
        if skipping_toc:
            if _HEADING_RE.match(line):
                skipping_toc = False
                out.append(line)
            continue
        out.append(line)
    return out


def _normalize_heading_levels(lines: list[str]) -> list[str]:
    """Evita saltos bruscos de nível de heading (ex.: # para ###), fora de blocos de código."""
    out: list[str] = []
    in_fence = False
    last_level = 0
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            out.append(line)
            continue
        if not in_fence:
            m = _HEADING_RE.match(line)
            if m:
                raw_level = len(m.group(1))
                title = m.group(2).strip()
                new_level = (
                    1 if last_level == 0 and raw_level > 1 else min(raw_level, last_level + 1)
                )
                if last_level == 0:
                    new_level = min(raw_level, 2)
                last_level = new_level
                out.append(f"{'#' * new_level} {title}")
                continue
        out.append(line)
    return out
