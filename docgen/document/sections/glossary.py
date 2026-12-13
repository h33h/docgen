"""Glossary and abbreviations section renderer."""

from docx.oxml import OxmlElement

from docgen.config.document import GlossarySection, HeadingBlock
from docgen.document.blocks import BlockRendererRegistry, RenderContext
from docgen.document.blocks.table import apply_table_borders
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
        table = context.doc.add_table(rows=len(entries), cols=2)
        apply_table_borders(table, context.doc, context.config.style_profile.tables.borders)
        for row_index, entry in enumerate(entries):
            row = table.rows[row_index]
            row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
            term_para = row.cells[0].paragraphs[0]
            term_para.style = STYLE_NAMES["table_cell"]
            term_para.add_run(context.resolve(entry.term))
            def_para = row.cells[1].paragraphs[0]
            def_para.style = STYLE_NAMES["table_cell"]
            context.inline(def_para, entry.definition)
        return
    for entry in entries:
        paragraph = context.doc.add_paragraph(style=STYLE_NAMES["glossary"])
        paragraph.add_run(f"{context.resolve(entry.term)} – ")
        context.inline(paragraph, entry.definition)
