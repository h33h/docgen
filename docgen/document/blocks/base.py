"""Block rendering registry and shared context."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from docx.document import Document as DocxDocument
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph

from docgen.config.citations import note_fragments
from docgen.config.document import ContentBlock, DocumentConfig, DocumentSection, TocSection
from docgen.config.numbering import NumberingPlan, plan_document
from docgen.document.citations import CitationRegistry
from docgen.document.footnotes import Footnotes
from docgen.document.formatter import INLINE_STYLES
from docgen.project.markdown import inline_spans
from docgen.resources import ResourceRegistry


@dataclass
class RenderContext:
    doc: DocxDocument
    config: DocumentConfig
    citations: CitationRegistry
    project_root: Path
    temp_dir: Path | None
    text_only: bool = False
    first_section: DocumentSection | None = None
    plan: NumberingPlan = field(init=False)
    footnotes: Footnotes = field(init=False)
    resources: ResourceRegistry = field(init=False)
    page_references: list = field(init=False, default_factory=list)
    headings: list[tuple[int, Paragraph, str | None]] = field(init=False, default_factory=list)
    contents: list[tuple[TocSection, Paragraph, int]] = field(init=False, default_factory=list)

    def __post_init__(self):
        self.plan = plan_document(self.config)
        self.resources = ResourceRegistry(self.config.resources)
        self.footnotes = Footnotes(self.doc)

    def resolve(self, text: str) -> str:
        resolved = self.citations.replace(self.plan.resolve(text))
        return resolved.replace("\r\n", "\n").replace("\r", "\n")

    def render_span(self, paragraph: Paragraph, span, *, bold=None, italic=None):
        for is_note, value in note_fragments(span.text, self.config.footnotes):
            if is_note:
                self.footnotes.insert(paragraph, self.resolve(value))
            elif value:
                style = INLINE_STYLES.get((span.code, bool(span.href)))
                run = paragraph.add_run(self.resolve(value), style=style)
                run.bold = span.strong or bold
                run.italic = span.emphasis or italic
                if span.href:
                    relationship = paragraph.part.relate_to(span.href, RT.HYPERLINK, is_external=True)
                    link = OxmlElement("w:hyperlink")
                    link.set(qn("r:id"), relationship)
                    link.append(run._r)
                    paragraph._p.append(link)

    def inline(
        self,
        paragraph: Paragraph,
        text: str,
        *,
        markup=None,
        math=None,
        bold=None,
        italic=None,
    ):
        if not math and "{{field:" not in text:
            for span in inline_spans(text, markup):
                self.render_span(paragraph, span, bold=bold, italic=italic)
            return
        from docgen.document.blocks.formula import add_equation
        from docgen.document.fields import add_count_field
        from docgen.project.markdown import InlineSpan, paragraph_inline_chunks

        for kind, value, span in paragraph_inline_chunks(text, markup, math):
            if kind == "field":
                add_count_field(paragraph, value, self)
            elif kind == "math":
                add_equation(paragraph, value, math)
            elif span is not None:
                self.render_span(
                    paragraph,
                    InlineSpan(value, span.strong, span.emphasis, span.code, span.href),
                    bold=bold,
                    italic=italic,
                )
            else:
                for inner in inline_spans(value, None):
                    self.render_span(paragraph, inner, bold=bold, italic=italic)


BlockRenderer = Callable[[ContentBlock, RenderContext], None]


class BlockRendererRegistry:
    _renderers: dict[str, BlockRenderer] = {}

    @classmethod
    def register(cls, type_name: str):
        def decorator(renderer: BlockRenderer):
            if type_name in cls._renderers:
                raise ValueError(f"duplicate block type: {type_name}")
            cls._renderers[type_name] = renderer
            return renderer

        return decorator

    @classmethod
    def render(cls, block: ContentBlock, context: RenderContext) -> None:
        if context.text_only and block.type in {"figure", "figure_group", "table"}:
            return
        renderer = cls._renderers.get(block.type)
        if renderer is None:
            from docgen.components import render
            return render("block", block, context)
        renderer(block, context)
