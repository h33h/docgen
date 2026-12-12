"""Generic content section."""

from docgen.config.document import ContentSection, HeadingBlock
from docgen.document.blocks import BlockRendererRegistry, RenderContext
from docgen.document.formatter import STYLE_NAMES

from .base import SectionRendererRegistry


@SectionRendererRegistry.register("content")
def render_content(section: ContentSection, context: RenderContext) -> None:
    if section.title:
        title = section.title
        number = context.plan.number(section)
        if number and section.role == "appendix":
            label = f"{context.config.numbering.appendix_label} {number}".strip()
            context.doc.add_paragraph(label, style=STYLE_NAMES["appendix_label"])
        elif number:
            title = f"{number} {title}"
        BlockRendererRegistry.render(
            HeadingBlock(
                type="heading",
                text=title,
                level=section.level,
                alignment=section.title_alignment,
                include_in_toc=section.include_in_toc,
            ),
            context,
        )
    for block in section.content or []:
        BlockRendererRegistry.render(block, context)
