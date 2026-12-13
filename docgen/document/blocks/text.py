"""Paragraph and heading blocks."""

from docx.shared import Pt

from docgen.config.document import HeadingBlock, ParagraphBlock
from docgen.document.formatter import paragraph_alignment

from .base import BlockRendererRegistry, RenderContext


@BlockRendererRegistry.register("paragraph")
def render_paragraph(block: ParagraphBlock, context: RenderContext) -> None:
    paragraph = context.doc.add_paragraph(style=context.style_name("body"))
    if block.alignment is not None:
        paragraph.alignment = paragraph_alignment(block.alignment)
    if block.space_before_pt is not None:
        paragraph.paragraph_format.space_before = Pt(block.space_before_pt)
    if block.space_after_pt is not None:
        paragraph.paragraph_format.space_after = Pt(block.space_after_pt)
    context.inline(
        paragraph,
        block.text,
        markup=block.markup,
        math=block.math,
        bold=block.bold,
        italic=block.italic,
    )


@BlockRendererRegistry.register("heading")
def render_heading(block: HeadingBlock, context: RenderContext) -> None:
    paragraph = context.doc.add_paragraph(style=context.heading_style_name(block.level, block.include_in_toc))
    if block.alignment is not None:
        paragraph.alignment = paragraph_alignment(block.alignment)
    prefix = context.plan.heading_prefix(block)
    if prefix:
        paragraph.add_run(f"{prefix} ")
    context.inline(paragraph, block.text, markup=block.markup)
    if block.include_in_toc:
        context.headings.append((block.level, paragraph, None))
