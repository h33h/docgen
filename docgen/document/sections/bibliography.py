"""Bibliography section based on first citation use."""

from docgen.config.document import BibliographySection, HeadingBlock
from docgen.document.blocks import BlockRendererRegistry, RenderContext
from docgen.document.formatter import STYLE_NAMES

from .base import SectionRendererRegistry


@SectionRendererRegistry.register("bibliography")
def render_bibliography(section: BibliographySection, context: RenderContext) -> None:
    if section.title:
        BlockRendererRegistry.render(
            HeadingBlock(type="heading", text=section.title, level=1), context
        )
    for number, reference in context.citations.used_entries():
        prefix = section.prefix.format(number=number)
        entry = context.config.bibliography_style.format_entry(reference)
        context.doc.add_paragraph(prefix + entry, style=STYLE_NAMES["bibliography"])
