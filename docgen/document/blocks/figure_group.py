"""Composite figure grid renderer with per-subfigure labels and a shared caption."""

from math import ceil

from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches

from docgen.config.common import Alignment
from docgen.config.document import FigureGroupBlock
from docgen.document.formatter import paragraph_alignment

from .base import BlockRendererRegistry, RenderContext
from .figure import add_figure_media
from .table import apply_table_borders

_TABLE_ALIGNMENTS = {
    Alignment.LEFT: WD_TABLE_ALIGNMENT.LEFT,
    Alignment.CENTER: WD_TABLE_ALIGNMENT.CENTER,
    Alignment.RIGHT: WD_TABLE_ALIGNMENT.RIGHT,
    Alignment.JUSTIFY: WD_TABLE_ALIGNMENT.CENTER,
}


def _set_cell_margins(table, lr_twips: int = 58) -> None:
    tbl_pr = table._tbl.tblPr
    existing = tbl_pr.find(qn("w:tblCellMar"))
    if existing is not None:
        tbl_pr.remove(existing)
    mar = OxmlElement("w:tblCellMar")
    for side, val in (("top", 0), ("bottom", 0), ("left", lr_twips), ("right", lr_twips)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        mar.append(node)
    tbl_pr.insert_element_before(mar, "w:tblLook")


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
    table.alignment = _TABLE_ALIGNMENTS[profile.alignment]
    _set_cell_margins(table)
    usable_cell_in = max(0.1, cell_width_in - 0.08)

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
            pic_para.style = context.style_name("figure")
            fig_style = context.config.style_profile.styles.figure
            if fig_style.first_line_indent_cm is None or fig_style.first_line_indent_cm == 0:
                pic_para.paragraph_format.first_line_indent = Cm(0)
            if fig_style.alignment is None:
                pic_para.alignment = paragraph_alignment(profile.alignment)
            pic_para.paragraph_format.keep_with_next = True
            preferred = sub.width_inches or resource.width_inches or (usable_cell_in * 0.94)
            media_width = Inches(min(preferred, usable_cell_in))
            add_figure_media(
                pic_para, resource, media_width, native=sub.native, vector=sub.vector, context=context
            )

            sub_caption = context.plan.subfigure_caption(block, sub_index, resource.caption)
            cap_para = cell.add_paragraph(style=context.style_name("figure_caption"))
            context.inline(cap_para, sub_caption)
            context.register_node(sub, cap_para, implicit_ref=sub.ref)
            if has_trailing:
                cap_para.paragraph_format.keep_with_next = True

    group_anchor = table.cell(0, 0).paragraphs[0]
    if caption:
        cap_para = context.doc.add_paragraph(style=context.style_name("figure_caption"))
        context.inline(cap_para, caption)
        list_label = context.resolve(context.plan.strip_pagerefs(caption))
        context.record_list_entry("figures", cap_para, list_label)
        group_anchor = cap_para
        if block.note:
            cap_para.paragraph_format.keep_with_next = True
    context.register_node(block, group_anchor)
    if block.note:
        note = context.doc.add_paragraph(style=context.style_name("note"))
        context.inline(note, block.note)
