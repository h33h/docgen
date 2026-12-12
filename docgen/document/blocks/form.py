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
from docgen.document.formatter import STYLE_NAMES, DocumentFormatter

from .base import BlockRendererRegistry, RenderContext
from .table import _prevent_row_split, apply_table_borders


def _cell_style(cell: FormCell, context: RenderContext, styles: dict) -> str:
    overrides = cell.model_dump(include=set(DocumentTextStyle.model_fields), exclude_none=True)
    if not overrides:
        return STYLE_NAMES["form"]
    key = tuple(overrides.items())
    if key not in styles:
        name = f"Docgen Form {len(context.doc.styles)}"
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
    for column, weight in zip(table.columns, weights):
        column.width = Emu(round(weight / total * available))
    styles = {}
    for index, (row, values) in enumerate(zip(table.rows, block.rows)):
        _prevent_row_split(row)
        if block.row_heights_cm and block.row_heights_cm[index] is not None:
            row.height = Cm(block.row_heights_cm[index])
            row.height_rule = (
                WD_ROW_HEIGHT_RULE.EXACTLY if block.height_rule == "exact" else WD_ROW_HEIGHT_RULE.AT_LEAST
            )
        cells = row.cells
        for column, cell in zip(table.columns, cells):
            cell.width = column.width
        start = 0
        for value in values:
            cell = cells[start]
            start += value.column_span
            if value.column_span > 1:
                cell = cell.merge(cells[start - 1])
            if value.vertical_alignment:
                cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT[value.vertical_alignment.upper()]
            if value.signature_line:
                _signature(cell)
            paragraph = cell.paragraphs[0]
            paragraph.style = _cell_style(value, context, styles)
            paragraph.add_run(context.resolve(value.text))
