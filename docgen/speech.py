"""Build an editable defense speech DOCX model from a PresentationConfig."""

from __future__ import annotations

import re
from pathlib import Path

from docgen.config.document import (
    ContentSection,
    DocumentConfig,
    DocumentMetadata,
    HeadingBlock,
    ParagraphBlock,
)
from docgen.config.document_style import DocumentStyleProfile
from docgen.config.loader import LoadedProject
from docgen.config.paths import resolve_project_path
from docgen.config.presentation import PresentationConfig
from docgen.project.files import inherit, read_json
from docgen.project.inputs import profile


_DOC_TOKEN = re.compile(r"\{\{(?=(?:cite|ref|pageref|footnote|field):)")


def _safe_speech_text(text: str) -> str:
    """Keep literal presentation tokens visible without triggering DOCX citation/ref/field parsing."""
    return _DOC_TOKEN.sub("{\u200b{", text)


def format_duration(seconds: int) -> str:
    """Format a non-negative duration in seconds as MM:SS."""
    minutes, secs = divmod(max(0, int(seconds)), 60)
    return f"{minutes:02d}:{secs:02d}"


def _slide_title(slide, config: PresentationConfig) -> str | None:
    if slide.type == "title":
        title = slide.title or config.title
    else:
        title = getattr(slide, "title", None)
    if not title:
        return None
    cleaned = " ".join(str(title).split())
    return cleaned or None


def resolve_speech_style(
    project: LoadedProject, documents: dict[Path, LoadedProject] | None = None
) -> DocumentStyleProfile:
    """Use the linked document's style profile when available, otherwise neutral defaults."""
    source_doc = project.config.source_document
    if source_doc is not None:
        doc_path = resolve_project_path(project.root, source_doc)
        if documents and doc_path in documents:
            doc_project = documents[doc_path]
            if isinstance(doc_project.config, DocumentConfig):
                return doc_project.config.style_profile
        from docgen.config.loader import _resolve_header_footer_logos, load_project

        try:
            loaded_doc = load_project(doc_path)
            if isinstance(loaded_doc.config, DocumentConfig):
                return loaded_doc.config.style_profile
        except Exception:
            raw = read_json(doc_path)
            if isinstance(raw, dict):
                raw = inherit(doc_path.parent, raw, "template", (doc_path,))
                if "style_profile" in raw:
                    sp = profile(raw["style_profile"], doc_path.parent, doc_path, DocumentStyleProfile)
                    updates = {}
                    nh = _resolve_header_footer_logos(sp.header, doc_path.parent, "document", "style_profile.header")
                    if nh is not sp.header:
                        updates["header"] = nh
                    nf = _resolve_header_footer_logos(sp.footer, doc_path.parent, "document", "style_profile.footer")
                    if nf is not sp.footer:
                        updates["footer"] = nf
                    return sp.model_copy(update=updates) if updates else sp
    return DocumentStyleProfile(kind="document_style")


def speech_document_project(
    project: LoadedProject,
    output: Path,
    *,
    style_profile: DocumentStyleProfile | None = None,
    documents: dict[Path, LoadedProject] | None = None,
) -> LoadedProject:
    """Create a LoadedProject(DocumentConfig) containing the timed defense speech."""
    if not isinstance(project.config, PresentationConfig):
        raise TypeError("speech export requires a PresentationConfig")
    config = project.config
    resolved_style = style_profile or resolve_speech_style(project, documents)
    total_slides = len(config.slides)
    total_seconds = sum(slide.duration_seconds or 0 for slide in config.slides)

    blocks: list[HeadingBlock | ParagraphBlock] = [
        HeadingBlock(type="heading", level=1, text=_safe_speech_text(config.title)),
    ]
    if config.subtitle:
        blocks.append(ParagraphBlock(type="paragraph", text=_safe_speech_text(config.subtitle), italic=True))
    meta_parts = [
        f"Слайдов: {total_slides}",
        f"Общая длительность: {format_duration(total_seconds)}",
    ]
    if config.author:
        meta_parts.append(f"Автор: {_safe_speech_text(config.author)}")
    blocks.append(ParagraphBlock(type="paragraph", text=" · ".join(meta_parts), bold=True))

    elapsed = 0
    for index, slide in enumerate(config.slides, 1):
        parts = [f"Слайд {index}"]
        if slide.duration_seconds is not None:
            start = elapsed
            elapsed += slide.duration_seconds
            parts.append(f"{format_duration(start)}–{format_duration(elapsed)}")
        title = _slide_title(slide, config)
        if title:
            parts.append(_safe_speech_text(title))
        blocks.append(HeadingBlock(type="heading", level=2, text=" · ".join(parts)))

        notes = (slide.notes or "").replace("\r\n", "\n").replace("\r", "\n").strip()
        if notes:
            for paragraph in re.split(r"\n\s*\n", notes):
                cleaned = paragraph.strip()
                if cleaned:
                    blocks.append(ParagraphBlock(type="paragraph", text=_safe_speech_text(cleaned)))
        else:
            blocks.append(ParagraphBlock(type="paragraph", text="[Заметки для слайда не заданы]", italic=True))

    doc_config = DocumentConfig(
        kind="document",
        output=Path(output.name),
        metadata=DocumentMetadata(
            title=config.title[:255],
            author=config.author[:255] if config.author else None,
        ),
        style_profile=resolved_style,
        sections=[ContentSection(type="content", content=blocks)],
    )
    return LoadedProject(
        config=doc_config,
        source=project.source,
        root=project.root,
        name=f"{project.target_name}-speech",
    )
