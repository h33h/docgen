"""Block rendering registry and shared context."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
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

_REF_OR_PAGEREF = re.compile(r"(\{\{(?:pageref|ref):([\w.-]+)\}\})")
_PAGEREF_ONLY = re.compile(r"(\{\{pageref:([\w.-]+)\}\})")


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
    object_lists: list[tuple[str, Paragraph, int]] = field(init=False, default_factory=list)
    list_entries: dict[str, list[tuple[Paragraph, str]]] = field(
        init=False,
        default_factory=lambda: {"figures": [], "tables": [], "listings": []},
    )
    target_paragraphs: dict[str, Paragraph] = field(init=False, default_factory=dict)
    used_bookmarks: set[str] = field(init=False, default_factory=set)
    _list_section_kinds: frozenset[str] = field(init=False, default_factory=frozenset)

    def __post_init__(self):
        self.plan = plan_document(self.config)
        existing_names = set(self.doc._element.xpath(".//w:bookmarkStart/@w:name"))
        if existing_names:
            used = set(existing_names)
            next_idx = 1
            for key, bm in list(self.plan.targets.items()):
                if bm in used:
                    while f"_DocgenRef{next_idx}" in used:
                        next_idx += 1
                    bm = f"_DocgenRef{next_idx}"
                    self.plan.targets[key] = bm
                used.add(bm)
        self.resources = ResourceRegistry(self.config.resources)
        self.footnotes = Footnotes(
            self.doc,
            footnote_style=self.style_name("footnote"),
            marker_style=self.style_name("footnote_reference"),
        )
        self._list_section_kinds = frozenset(
            s.type.removeprefix("list_of_")
            for s in self.config.sections
            if s.type in {"list_of_figures", "list_of_tables", "list_of_listings"}
        )

    def style_name(self, role: str) -> str:
        return self.config.style_profile.style_name(role)

    def heading_style_name(self, level: int, include_in_toc: bool = True) -> str:
        return self.config.style_profile.heading_style_name(level, include_in_toc)

    def inline_style_name(self, code: bool, link: bool) -> str | None:
        return self.config.style_profile.inline_style_name(code, link)

    def record_list_entry(self, kind: str, paragraph: Paragraph, label: str) -> None:
        if not label:
            return
        self.list_entries[kind].append((paragraph, label))
        if kind in self._list_section_kinds:
            from docgen.document.fields import add_tc_field

            tc_id = {"figures": "F", "tables": "T", "listings": "L"}[kind]
            add_tc_field(paragraph, label, 1, identifier=tc_id)

    def register_target(self, key: str | None, paragraph: Paragraph | None) -> None:
        if key and paragraph is not None and key in self.plan.targets and key not in self.target_paragraphs:
            self.target_paragraphs[key] = paragraph

    def register_node(self, node, paragraph: Paragraph | None, *, implicit_ref: str | None = None) -> None:
        if paragraph is None:
            return
        node_id = getattr(node, "id", None)
        if node_id:
            self.register_target(node_id, paragraph)
        elif implicit_ref and implicit_ref not in self.plan.explicit_ids:
            self.register_target(implicit_ref, paragraph)

    def resolve(self, text: str) -> str:
        resolved = self.citations.replace(self.plan.resolve(text))
        return resolved.replace("\r\n", "\n").replace("\r", "\n")

    @staticmethod
    def _style_run(run, span, *, bold=None, italic=None) -> None:
        run.bold = span.strong or bold
        run.italic = span.emphasis or italic
        if getattr(span, "strike", False):
            run.font.strike = True
        if getattr(span, "superscript", False):
            run.font.superscript = True
        if getattr(span, "subscript", False):
            run.font.subscript = True

    def _emit_run(self, paragraph: Paragraph, text: str, span, *, bold=None, italic=None, anchor: str | None = None):
        style = self.inline_style_name(span.code, bool(span.href))
        run = paragraph.add_run(text, style=style)
        self._style_run(run, span, bold=bold, italic=italic)
        if span.href:
            relationship = paragraph.part.relate_to(span.href, RT.HYPERLINK, is_external=True)
            link = OxmlElement("w:hyperlink")
            link.set(qn("r:id"), relationship)
            link.append(run._r)
            paragraph._p.append(link)
        elif anchor:
            link = OxmlElement("w:hyperlink")
            link.set(qn("w:anchor"), anchor)
            link.append(run._r)
            paragraph._p.append(link)

    def _emit_pageref(self, paragraph: Paragraph, key: str, span, *, bold=None, italic=None) -> None:
        from docgen.document.fields import begin_field, enable_updates, field_mark

        bm = self.plan.bookmark_name(key)
        self.used_bookmarks.add(key)
        enable_updates(self.doc)
        style = self.inline_style_name(span.code, False)
        start_run = paragraph.add_run(style=style)
        self._style_run(start_run, span, bold=bold, italic=italic)
        begin_field(start_run, f" PAGEREF {bm} \\h ")
        end_run = paragraph.add_run(style=style)
        self._style_run(end_run, span, bold=bold, italic=italic)
        end_run._r.append(field_mark("end"))

    def render_span(self, paragraph: Paragraph, span, *, bold=None, italic=None):
        link_refs = self.config.numbering.link_references and not span.href
        pattern = _REF_OR_PAGEREF if link_refs else _PAGEREF_ONLY
        for is_note, value in note_fragments(span.text, self.config.footnotes):
            if is_note:
                self.footnotes.insert(paragraph, self.resolve(self.plan.strip_pagerefs(value)))
                continue
            if not value:
                continue
            if "{{pageref:" not in value and (not link_refs or "{{ref:" not in value):
                self._emit_run(paragraph, self.resolve(value), span, bold=bold, italic=italic)
                continue
            pos = 0
            for match in pattern.finditer(value):
                if match.start() > pos:
                    self._emit_run(paragraph, self.resolve(value[pos : match.start()]), span, bold=bold, italic=italic)
                token, key = match[1], match[2]
                if token.startswith("{{pageref:"):
                    self._emit_pageref(paragraph, key, span, bold=bold, italic=italic)
                else:
                    label = self.plan.resolve(token)
                    anchor = self.plan.bookmark_name(key) if key in self.plan.targets else None
                    if anchor:
                        self.used_bookmarks.add(key)
                    self._emit_run(paragraph, label, span, bold=bold, italic=italic, anchor=anchor)
                pos = match.end()
            if pos < len(value):
                self._emit_run(paragraph, self.resolve(value[pos:]), span, bold=bold, italic=italic)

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
        from docgen.project.markdown import paragraph_inline_chunks

        for kind, value, span in paragraph_inline_chunks(text, markup, math):
            if kind == "field":
                add_count_field(paragraph, value, self)
            elif kind == "math":
                add_equation(paragraph, value, math)
            elif span is not None:
                self.render_span(
                    paragraph,
                    replace(span, text=value),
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
        before = len(context.doc.paragraphs)
        if renderer is None:
            from docgen.components import render
            render("block", block, context)
        else:
            renderer(block, context)
        if block.id and block.id not in context.target_paragraphs and len(context.doc.paragraphs) > before:
            context.register_target(block.id, context.doc.paragraphs[before])
