"""Table resource block renderer."""

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm

from docgen.config.document import TableBlock
from docgen.document.formatter import STYLE_NAMES, paragraph_alignment
from docgen.document.tables import TablePart, table_parts

from .base import BlockRendererRegistry, RenderContext


def _prevent_row_split(row) -> None:
    row_properties = row._tr.get_or_add_trPr()
    row_properties.append(OxmlElement("w:cantSplit"))


def _repeat_header(row) -> None:
    row_properties = row._tr.get_or_add_trPr()
    header = OxmlElement("w:tblHeader")
    header.set(qn("w:val"), "true")
    row_properties.append(header)


@BlockRendererRegistry.register("table")
def render_table(block: TableBlock, context: RenderContext) -> None:
    resource = context.resources.table(block.ref)
    parts = list(table_parts(block, resource, context.plan))
    last_table = None
    for part in parts:
        if part.caption or part.continued:
            p = context.doc.add_paragraph(context.resolve(part.caption), style=STYLE_NAMES["table_caption"])
            if part.continued:
                p.paragraph_format.page_break_before = True
        last_table = _render_part(part, block, context, resource)
    if block.note and last_table is not None:
        for cell in last_table.rows[-1].cells:
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.keep_with_next = True
        note = context.doc.add_paragraph(style=STYLE_NAMES["note"])
        context.inline(
            note,
            block.note,
            markup=block.effective_markup(resource),
            math=block.effective_math(resource),
        )


def apply_table_borders(table, doc, borders: str) -> None:
    name = "Table Grid" if borders == "grid" else "Normal Table"
    if name in doc.styles:
        table.style = name
        return
    if borders == "grid":
        tbl_borders = OxmlElement("w:tblBorders")
        for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
            edge = OxmlElement(f"w:{side}")
            edge.set(qn("w:val"), "single")
            edge.set(qn("w:sz"), "4")
            edge.set(qn("w:space"), "0")
            edge.set(qn("w:color"), "auto")
            tbl_borders.append(edge)
        table._tbl.tblPr.insert_element_before(tbl_borders, "w:shd", "w:tblLayout", "w:tblCellMar", "w:tblLook")


def _render_part(part: TablePart, block: TableBlock, context: RenderContext, resource):
    from docgen.config.common import Alignment

    table = context.doc.add_table(rows=len(part.rows), cols=len(part.rows[0]))
    appearance = context.config.style_profile.tables
    apply_table_borders(table, context.doc, appearance.borders)
    table.autofit = resource.column_widths_cm is None

    markup = block.effective_markup(resource)
    math = block.effective_math(resource)
    if resource.column_widths_cm:
        for column, width in zip(table.columns, resource.column_widths_cm):
            column.width = Cm(width)
    for row_index, values_row in enumerate(part.rows):
        row = table.rows[row_index]
        _prevent_row_split(row)
        is_header = row_index < part.header_rows
        is_col_numbers = row_index == part.column_number_row
        if is_header:
            _repeat_header(row)
        for column_index, value in enumerate(values_row):
            cell = row.cells[column_index]
            paragraph = cell.paragraphs[0]
            paragraph.style = STYLE_NAMES["table_header" if is_header else "table_cell"]
            if is_col_numbers:
                paragraph.alignment = paragraph_alignment(Alignment.CENTER)
            elif block.column_alignments:
                paragraph.alignment = paragraph_alignment(block.column_alignments[column_index])
            # An empty run becomes a stray paragraph when python-docx merges cells.
            if value:
                if is_col_numbers:
                    paragraph.add_run(value)
                else:
                    context.inline(paragraph, value, markup=markup, math=math)
            if is_header and appearance.header_fill_color:
                shading = OxmlElement("w:shd")
                shading.set(qn("w:val"), "clear")
                shading.set(qn("w:fill"), appearance.header_fill_color[1:])
                cell._tc.get_or_add_tcPr().append(shading)
            if resource.column_widths_cm is not None:
                cell.width = Cm(resource.column_widths_cm[column_index])
    for merge in part.merges:
        first = table.cell(merge.row, merge.column)
        last = table.cell(merge.row + merge.row_span - 1, merge.column + merge.column_span - 1)
        first.merge(last)
    return table
