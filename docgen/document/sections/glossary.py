"""Glossary and abbreviations section renderer."""

from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from docgen.config.document import GlossarySection, HeadingBlock
from docgen.document.blocks import BlockRendererRegistry, RenderContext
from docgen.document.blocks.table import _set_table_cell_padding, apply_table_borders
from docgen.document.formatter import STYLE_NAMES

from .base import SectionRendererRegistry


@SectionRendererRegistry.register("glossary")
def render_glossary(section: GlossarySection, context: RenderContext) -> None:
    if section.title:
        BlockRendererRegistry.render(
            HeadingBlock(type="heading", text=section.title, level=1), context
        )
    entries = section.ordered_entries()
    if not entries:
        return
    if section.layout == "table":
        appearance = context.config.style_profile.tables
        table = context.doc.add_table(rows=len(entries), cols=2)
        apply_table_borders(
            table,
            context.doc,
            appearance.borders,
            color=appearance.border_color,
            width_pt=appearance.border_width_pt,
        )
        if appearance.cell_padding_cm is not None:
            _set_table_cell_padding(table, appearance.cell_padding_cm)
        for row_index, entry in enumerate(entries):
            row = table.rows[row_index]
            row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
            term_para = row.cells[0].paragraphs[0]
            term_para.style = STYLE_NAMES["table_cell"]
            context.inline(term_para, entry.term)
            def_para = row.cells[1].paragraphs[0]
            def_para.style = STYLE_NAMES["table_cell"]
            context.inline(def_para, entry.definition)
            if appearance.zebra_fill_color and row_index % 2 == 1:
                for cell in row.cells:
                    shading = OxmlElement("w:shd")
                    shading.set(qn("w:val"), "clear")
                    shading.set(qn("w:fill"), appearance.zebra_fill_color[1:])
                    cell._tc.get_or_add_tcPr().append(shading)
        return
    for entry in entries:
        paragraph = context.doc.add_paragraph(style=STYLE_NAMES["glossary"])
        context.inline(paragraph, f"{entry.term} – {entry.definition}")
