"""Image, rendered diagram and editable Office chart blocks."""

from docx.shared import Cm, Inches

from docgen.config.document import FigureBlock
from docgen.config.resources import ImageFigure
from docgen.document.formatter import STYLE_NAMES, paragraph_alignment

from .base import BlockRendererRegistry, RenderContext


def add_figure_media(paragraph, resource, width, *, native: bool, context: RenderContext) -> None:
    if native:
        from docgen.document.charts import add_chart

        add_chart(paragraph, resource, width)
        return
    if isinstance(resource, ImageFigure):
        image_path = resource.path
    else:
        if context.temp_dir is None:
            raise RuntimeError("diagram rendering requires a temporary directory")
        from docgen.diagrams import DiagramRegistry

        image_path = DiagramRegistry.render(resource, context.temp_dir)
    paragraph.add_run().add_picture(str(image_path), width=width)


@BlockRendererRegistry.register("figure")
def render_figure(block: FigureBlock, context: RenderContext) -> None:
    resource = context.resources.figure(block.ref)
    paragraph = context.doc.add_paragraph()
    paragraph.paragraph_format.first_line_indent = Cm(0)
    profile = context.config.style_profile.figures
    paragraph.alignment = paragraph_alignment(profile.alignment)
    width = Inches(block.width_inches or resource.width_inches or profile.width_inches)
    add_figure_media(paragraph, resource, width, native=block.native, context=context)
    caption = context.plan.caption(block, resource.caption)
    anchor = paragraph
    if caption:
        paragraph.paragraph_format.keep_with_next = True
        resolved_caption = context.resolve(caption)
        anchor = context.doc.add_paragraph(resolved_caption, style=STYLE_NAMES["figure_caption"])
        context.record_list_entry("figures", anchor, resolved_caption)
    context.register_node(block, anchor, implicit_ref=block.ref)
    if block.note:
        anchor.paragraph_format.keep_with_next = True
        note = context.doc.add_paragraph(style=STYLE_NAMES["note"])
        context.inline(note, block.note)
