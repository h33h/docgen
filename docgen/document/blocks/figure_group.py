"""Composite figure grid renderer with per-subfigure labels and a shared caption."""

from math import ceil

from docx.oxml import OxmlElement
from docx.shared import Cm, Inches

from docgen.config.document import FigureGroupBlock
from docgen.document.formatter import STYLE_NAMES, paragraph_alignment

from .base import BlockRendererRegistry, RenderContext
from .figure import add_figure_media
from .table import apply_table_borders


@BlockRendererRegistry.register("figure_group")
def render_figure_group(block: FigureGroupBlock, context: RenderContext) -> None:
    profile = context.config.style_profile.figures
    columns = min(block.columns, len(block.subfigures))
    row_count = ceil(len(block.subfigures) / columns)
    total_width_in = block.width_inches or profile.width_inches
    cell_width_in = total_width_in / columns

    table = context.doc.add_table(rows=row_count, cols=columns)
    apply_table_borders(table, context.doc, "none")
    table.autofit = False

    caption = context.plan.caption(block)
    has_trailing = bool(caption or block.note)

    for col in table.columns:
        col.width = Inches(cell_width_in)

    for row_index, row in enumerate(table.rows):
        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        for col_index in range(columns):
            cell = row.cells[col_index]
            cell.width = Inches(cell_width_in)
            sub_index = row_index * columns + col_index
            if sub_index >= len(block.subfigures):
                if has_trailing:
                    cell.paragraphs[0].paragraph_format.keep_with_next = True
                continue
            sub = block.subfigures[sub_index]
            resource = context.resources.figure(sub.ref)
            pic_para = cell.paragraphs[0]
            pic_para.paragraph_format.first_line_indent = Cm(0)
            pic_para.alignment = paragraph_alignment(profile.alignment)
            pic_para.paragraph_format.keep_with_next = True
            media_width = Inches(min(sub.width_inches or (cell_width_in * 0.94), cell_width_in))
            add_figure_media(pic_para, resource, media_width, native=sub.native, context=context)

            sub_caption = context.plan.subfigure_caption(block, sub_index, resource.caption)
            cap_para = cell.add_paragraph(context.resolve(sub_caption), style=STYLE_NAMES["figure_caption"])
            if has_trailing:
                cap_para.paragraph_format.keep_with_next = True

    if caption:
        cap_para = context.doc.add_paragraph(context.resolve(caption), style=STYLE_NAMES["figure_caption"])
        if block.note:
            cap_para.paragraph_format.keep_with_next = True
    if block.note:
        note = context.doc.add_paragraph(style=STYLE_NAMES["note"])
        context.inline(note, block.note)
