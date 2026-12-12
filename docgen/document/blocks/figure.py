"""Image, rendered diagram and editable Office chart blocks."""

from docx.shared import Cm, Inches

from docgen.config.document import FigureBlock
from docgen.config.resources import ImageFigure
from docgen.document.formatter import STYLE_NAMES, paragraph_alignment

from .base import BlockRendererRegistry, RenderContext


@BlockRendererRegistry.register("figure")
def render_figure(block: FigureBlock, context: RenderContext) -> None:
    resource = context.resources.figure(block.ref)
    paragraph = context.doc.add_paragraph()
    paragraph.paragraph_format.first_line_indent = Cm(0)
    profile = context.config.style_profile.figures
    paragraph.alignment = paragraph_alignment(profile.alignment)
    width = Inches(block.width_inches or resource.width_inches or profile.width_inches)
    if block.native:
        from docgen.document.charts import add_chart

        add_chart(paragraph, resource, width)
    else:
        if isinstance(resource, ImageFigure):
            image_path = resource.path
        else:
            if context.temp_dir is None:
                raise RuntimeError("diagram rendering requires a temporary directory")
            from docgen.diagrams import DiagramRegistry

            image_path = DiagramRegistry.render(resource, context.temp_dir)
        paragraph.add_run().add_picture(str(image_path), width=width)
    caption = context.plan.caption(block, resource.caption)
    if caption:
        paragraph.paragraph_format.keep_with_next = True
        context.doc.add_paragraph(context.resolve(caption), style=STYLE_NAMES["figure_caption"])
