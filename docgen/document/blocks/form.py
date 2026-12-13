"""Editable grid for combinations of labels, details and signatures."""

from docx.enum.table import (
    WD_CELL_VERTICAL_ALIGNMENT,
    WD_ROW_HEIGHT_RULE,
    WD_TABLE_ALIGNMENT,
)
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Emu

from docgen.config.document import FormBlock, FormCell
from docgen.config.document_style import DocumentTextStyle
from docgen.config.resources import ImageFigure
from docgen.document.formatter import DocumentFormatter

from .base import BlockRendererRegistry, RenderContext
from .figure import add_figure_media, add_picture_maybe_svg
from .table import _prevent_row_split, apply_table_borders


def _cell_style(cell: FormCell, context: RenderContext, styles: dict) -> str:
    overrides = cell.model_dump(include=set(DocumentTextStyle.model_fields), exclude_none=True)
    base_name = context.style_name("form")
    if not overrides:
        return base_name
    key = tuple(overrides.items())
    if key not in styles:
        name = f"{base_name} {len(context.doc.styles)}"
        style = context.config.style_profile.styles.form.model_copy(update=overrides)
        DocumentFormatter.apply_text_style(context.doc, name, style)
        styles[key] = name
    return styles[key]


def _padding(table, cm: float) -> None:
    margins = OxmlElement("w:tblCellMar")
    for side in ("top", "left", "bottom", "right"):
        edge = OxmlElement(f"w:{side}")
        edge.set(qn("w:type"), "dxa")
        edge.set(qn("w:w"), str(Cm(cm).twips))
        margins.append(edge)
    table._tbl.tblPr.insert_element_before(margins, "w:tblLook")


def _signature(cell) -> None:
    borders = OxmlElement("w:tcBorders")
    edge = OxmlElement("w:bottom")
    edge.set(qn("w:val"), "single")
    edge.set(qn("w:sz"), "4")
    borders.append(edge)
    cell._tc.get_or_add_tcPr().insert_element_before(borders, "w:vAlign")


def _add_cell_image(paragraph, value: FormCell, span_width_emu: int, context: RenderContext) -> None:
    figure_ids = {f.id for f in context.config.resources.figures}
    if value.image in figure_ids:
        resource = context.resources.figure(value.image)
        if isinstance(resource, ImageFigure):
            image_path = resource.path
        else:
            width = Cm(value.image_width_cm) if value.image_width_cm is not None else Emu(span_width_emu)
            add_figure_media(paragraph, resource, width, native=False, context=context)
            return
    else:
        image_path = value.image
    kwargs = {}
    if value.image_width_cm is not None:
        kwargs["width"] = Cm(value.image_width_cm)
    if value.image_height_cm is not None:
        kwargs["height"] = Cm(value.image_height_cm)
    if not kwargs:
        kwargs["width"] = Emu(max(1, span_width_emu))
    add_picture_maybe_svg(paragraph, image_path, temp_dir=context.temp_dir, **kwargs)


@BlockRendererRegistry.register("form")
def render_form(block: FormBlock, context: RenderContext) -> None:
    widths = block.widths or [1] * block.columns
    table = context.doc.add_table(rows=len(block.rows), cols=len(widths))
    apply_table_borders(table, context.doc, block.borders)
    table.autofit = False
    if block.alignment:
        table.alignment = WD_TABLE_ALIGNMENT[block.alignment.upper()]
    if block.padding_cm is not None:
        _padding(table, block.padding_cm)
    section = context.doc.sections[-1]
    available = section.page_width - section.left_margin - section.right_margin
    if block.width_cm is not None:
        available = Cm(block.width_cm)
    maximum = max(widths)
    weights = [value / maximum for value in widths]
    total = sum(weights)
    col_widths = [Emu(round(weight / total * available)) for weight in weights]
    for column, col_width in zip(table.columns, col_widths):
        column.width = col_width
    for index, row in enumerate(table.rows):
        _prevent_row_split(row)
        if block.row_heights_cm and block.row_heights_cm[index] is not None:
            row.height = Cm(block.row_heights_cm[index])
            row.height_rule = (
                WD_ROW_HEIGHT_RULE.EXACTLY if block.height_rule == "exact" else WD_ROW_HEIGHT_RULE.AT_LEAST
            )
        for col_width, cell in zip(col_widths, row.cells):
            cell.width = col_width

    styles = {}
    for row_index, col_index, value in block.layout_cells():
        bottom_row = row_index + value.row_span - 1
        bottom_tc = table.cell(bottom_row, col_index)._tc
        cell = table.cell(row_index, col_index)
        if value.column_span > 1 or value.row_span > 1:
            end_cell = table.cell(bottom_row, col_index + value.column_span - 1)
            cell = cell.merge(end_cell)
        if value.vertical_alignment:
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT[value.vertical_alignment.upper()]
        if value.signature_line:
            borders = OxmlElement("w:tcBorders")
            edge = OxmlElement("w:bottom")
            edge.set(qn("w:val"), "single")
            edge.set(qn("w:sz"), "4")
            borders.append(edge)
            bottom_tc.get_or_add_tcPr().insert_element_before(borders, "w:shd", "w:tcMar", "w:vAlign")
        style_name = _cell_style(value, context, styles)
        paragraph = cell.paragraphs[0]
        paragraph.style = style_name
        markup = block.effective_markup(value)
        math = block.effective_math(value)
        if value.image is not None:
            span_emu = sum(int(col_widths[c]) for c in range(col_index, col_index + value.column_span))
            _add_cell_image(paragraph, value, span_emu, context)
            if value.text:
                text_para = cell.add_paragraph(style=style_name)
                context.inline(text_para, value.text, markup=markup, math=math)
        elif value.text:
            context.inline(paragraph, value.text, markup=markup, math=math)
    context.register_node(block, table.cell(0, 0).paragraphs[0])
