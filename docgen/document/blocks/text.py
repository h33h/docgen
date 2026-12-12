"""Paragraph and heading blocks."""

from docx.shared import Pt

from docgen.config.document import HeadingBlock, ParagraphBlock
from docgen.document.fields import add_count_field
from docgen.document.formatter import (
    STYLE_NAMES,
    heading_style_name,
    paragraph_alignment,
)
from docgen.project.markdown import InlineSpan, paragraph_inline_chunks

from .base import BlockRendererRegistry, RenderContext
from .formula import add_equation


@BlockRendererRegistry.register("paragraph")
def render_paragraph(block: ParagraphBlock, context: RenderContext) -> None:
    paragraph = context.doc.add_paragraph(style=STYLE_NAMES["body"])
    if block.alignment is not None:
        paragraph.alignment = paragraph_alignment(block.alignment)
    if block.space_before_pt is not None:
        paragraph.paragraph_format.space_before = Pt(block.space_before_pt)
    if block.space_after_pt is not None:
        paragraph.paragraph_format.space_after = Pt(block.space_after_pt)
    for kind, value, span in paragraph_inline_chunks(block.text, block.markup, block.math):
        if kind == "field":
            add_count_field(paragraph, value, context)
        elif kind == "math":
            add_equation(paragraph, value, block.math)
        elif span is not None:
            context.render_span(
                paragraph,
                InlineSpan(value, span.strong, span.emphasis, span.code, span.href),
                bold=block.bold,
                italic=block.italic,
            )
        else:
            context.inline(paragraph, value, markup=None, bold=block.bold, italic=block.italic)


@BlockRendererRegistry.register("heading")
def render_heading(block: HeadingBlock, context: RenderContext) -> None:
    paragraph = context.doc.add_paragraph(style=heading_style_name(block.level, block.include_in_toc))
    if block.alignment is not None:
        paragraph.alignment = paragraph_alignment(block.alignment)
    number = context.plan.number(block)
    if number:
        paragraph.add_run(f"{number} ")
    context.inline(paragraph, block.text, markup=block.markup)
    if block.include_in_toc:
        context.headings.append((block.level, paragraph))
