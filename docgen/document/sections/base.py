"""Section rendering registry."""

from typing import Callable

from docgen.config.document import DocumentSection
from docgen.document.blocks import RenderContext
from docgen.document.formatter import DocumentFormatter

SectionRenderer = Callable[[DocumentSection, RenderContext], None]


class SectionRendererRegistry:
    _renderers: dict[str, SectionRenderer] = {}

    @classmethod
    def register(cls, type_name: str):
        def decorator(renderer: SectionRenderer):
            if type_name in cls._renderers:
                raise ValueError(f"duplicate section type: {type_name}")
            cls._renderers[type_name] = renderer
            return renderer

        return decorator

    @classmethod
    def render(cls, section: DocumentSection, context: RenderContext) -> None:
        renderer = cls._renderers.get(section.type)
        if section.page is not None:
            if section is not (context.first_section or context.config.sections[0]):
                DocumentFormatter(context.config.style_profile).start_section(context.doc, section.page)
        elif section.page_break_before and (not context.text_only or section is not context.first_section):
            context.doc.add_page_break()
        before = len(context.doc.paragraphs)
        before_tables = len(context.doc.tables)
        if renderer is None:
            from docgen.components import render
            render("section", section, context)
        else:
            renderer(section, context)
        if section.id and section.id not in context.target_paragraphs:
            if len(context.doc.paragraphs) > before:
                context.register_target(section.id, context.doc.paragraphs[before])
            elif len(context.doc.tables) > before_tables:
                context.register_target(section.id, context.doc.tables[before_tables].cell(0, 0).paragraphs[0])
