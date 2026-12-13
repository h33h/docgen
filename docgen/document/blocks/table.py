"""Table resource block renderer."""

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm

from docgen.config.document import TableBlock
from docgen.document.formatter import paragraph_alignment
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
        cap_para = None
        if part.caption or part.continued:
            cap_para = context.doc.add_paragraph(style=context.style_name("table_caption"))
            if part.caption:
                context.inline(cap_para, part.caption)
            if part.continued:
                cap_para.paragraph_format.page_break_before = True
            elif part.caption:
                list_label = context.resolve(context.plan.strip_pagerefs(part.caption))
                context.record_list_entry("tables", cap_para, list_label)
        last_table = _render_part(part, block, context, resource)
        if not part.continued:
            anchor = cap_para if cap_para is not None else last_table.cell(0, 0).paragraphs[0]
            context.register_node(block, anchor, implicit_ref=block.ref)
    if block.note and last_table is not None:
        for cell in last_table.rows[-1].cells:
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.keep_with_next = True
        note = context.doc.add_paragraph(style=context.style_name("note"))
        context.inline(
            note,
            block.note,
            markup=block.effective_markup(resource),
            math=block.effective_math(resource),
        )


def _border_edge(side: str, val: str, sz: str | None = None, color: str | None = None):
    edge = OxmlElement(f"w:{side}")
    edge.set(qn("w:val"), val)
    if sz is not None:
        edge.set(qn("w:sz"), sz)
    edge.set(qn("w:space"), "0")
    if color is not None:
        edge.set(qn("w:color"), color)
    return edge


def _set_table_cell_padding(table, cm: float) -> None:
    tbl_pr = table._tbl.tblPr
    existing = tbl_pr.find(qn("w:tblCellMar"))
    if existing is not None:
        tbl_pr.remove(existing)
    margins = OxmlElement("w:tblCellMar")
    twips = str(Cm(cm).twips)
    for side in ("top", "left", "bottom", "right"):
        edge = OxmlElement(f"w:{side}")
        edge.set(qn("w:type"), "dxa")
        edge.set(qn("w:w"), twips)
        margins.append(edge)
    tbl_pr.insert_element_before(margins, "w:tblLook")


def _set_cell_bottom_border(cell, sz: str, color: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = tc_pr.find(qn("w:tcBorders"))
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        tc_pr.insert_element_before(borders, "w:shd", "w:tcMar", "w:vAlign")
    existing = borders.find(qn("w:bottom"))
    if existing is not None:
        borders.remove(existing)
    borders.append(_border_edge("bottom", "single", sz=sz, color=color))


def apply_table_borders(
    table,
    doc,
    borders: str,
    *,
    color: str | None = None,
    width_pt: float | None = None,
) -> None:
    if borders == "grid" and color is None and width_pt is None:
        if "Table Grid" in doc.styles:
            table.style = "Table Grid"
            return
    if "Normal Table" in doc.styles:
        table.style = "Normal Table"
    if borders == "none":
        return

    tbl_pr = table._tbl.tblPr
    existing = tbl_pr.find(qn("w:tblBorders"))
    if existing is not None:
        tbl_pr.remove(existing)
    tbl_borders = OxmlElement("w:tblBorders")
    if borders == "grid":
        sz = str(max(1, round((width_pt if width_pt is not None else 0.5) * 8)))
        edge_color = color[1:] if color else "auto"
        for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
            tbl_borders.append(_border_edge(side, "single", sz=sz, color=edge_color))
    elif borders == "booktabs":
        outer_sz = str(max(1, round((width_pt if width_pt is not None else 1.0) * 8)))
        edge_color = color[1:] if color else "000000"
        tbl_borders.append(_border_edge("top", "single", sz=outer_sz, color=edge_color))
        tbl_borders.append(_border_edge("left", "none"))
        tbl_borders.append(_border_edge("bottom", "single", sz=outer_sz, color=edge_color))
        tbl_borders.append(_border_edge("right", "none"))
        tbl_borders.append(_border_edge("insideH", "none"))
        tbl_borders.append(_border_edge("insideV", "none"))
    tbl_pr.insert_element_before(tbl_borders, "w:shd", "w:tblLayout", "w:tblCellMar", "w:tblLook")


def _render_part(part: TablePart, block: TableBlock, context: RenderContext, resource):
    from docgen.config.common import Alignment

    table = context.doc.add_table(rows=len(part.rows), cols=len(part.rows[0]))
    appearance = context.config.style_profile.tables
    apply_table_borders(
        table,
        context.doc,
        appearance.borders,
        color=appearance.border_color,
        width_pt=appearance.border_width_pt,
    )
    if appearance.cell_padding_cm is not None:
        _set_table_cell_padding(table, appearance.cell_padding_cm)
    table.autofit = resource.column_widths_cm is None

    markup = block.effective_markup(resource)
    math = block.effective_math(resource)
    booktabs_mid_sz = str(
        max(1, round((appearance.border_width_pt * 0.5 if appearance.border_width_pt is not None else 0.5) * 8))
    )
    booktabs_color = appearance.border_color[1:] if appearance.border_color else "000000"

    if resource.column_widths_cm:
        for column, width in zip(table.columns, resource.column_widths_cm):
            column.width = Cm(width)
    merge_origin_row: dict[tuple[int, int], int] = {}
    for merge in part.merges:
        for rr in range(merge.row, merge.row + merge.row_span):
            for cc in range(merge.column, merge.column + merge.column_span):
                merge_origin_row[(rr, cc)] = merge.row
    for row_index, values_row in enumerate(part.rows):
        row = table.rows[row_index]
        _prevent_row_split(row)
        is_header = row_index < part.header_rows
        is_last_header = part.header_rows > 0 and row_index == part.header_rows - 1
        is_col_numbers = row_index == part.column_number_row
        if is_header:
            _repeat_header(row)
        for column_index, value in enumerate(values_row):
            cell = row.cells[column_index]
            paragraph = cell.paragraphs[0]
            paragraph.style = context.style_name("table_header" if is_header else "table_cell")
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
            eff_row = merge_origin_row.get((row_index, column_index), row_index)
            is_zebra = (
                (not is_header)
                and eff_row >= part.header_rows
                and appearance.zebra_fill_color is not None
                and ((eff_row - part.header_rows) % 2 == 1)
            )
            fill_color = (
                appearance.header_fill_color
                if is_header and appearance.header_fill_color
                else (appearance.zebra_fill_color if is_zebra else None)
            )
            if fill_color:
                shading = OxmlElement("w:shd")
                shading.set(qn("w:val"), "clear")
                shading.set(qn("w:fill"), fill_color[1:])
                cell._tc.get_or_add_tcPr().append(shading)
            if appearance.borders == "booktabs" and is_last_header:
                _set_cell_bottom_border(cell, booktabs_mid_sz, booktabs_color)
            if resource.column_widths_cm is not None:
                cell.width = Cm(resource.column_widths_cm[column_index])
    for merge in part.merges:
        first = table.cell(merge.row, merge.column)
        last = table.cell(merge.row + merge.row_span - 1, merge.column + merge.column_span - 1)
        first.merge(last)
    return table
