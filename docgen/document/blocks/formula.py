"""Editable inline OMML, centered on its own line with a right-aligned number."""

from docx.enum.text import WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.shared import Emu

from docgen.config.document import FormulaBlock
from docgen.config.math import MathFormat, latex_xml
from docgen.document.formatter import STYLE_NAMES

from .base import BlockRendererRegistry, RenderContext


def add_equation(paragraph, expression: str, math_format: MathFormat) -> None:
    if math_format == "latex":
        paragraph._p.append(parse_xml(latex_xml(expression)))
        return
    math = OxmlElement("m:oMath")
    run = OxmlElement("m:r")
    text = OxmlElement("m:t")
    text.set(qn("xml:space"), "preserve")
    text.text = expression
    run.append(text)
    math.append(run)
    paragraph._p.append(math)


@BlockRendererRegistry.register("formula")
def render_formula(block: FormulaBlock, context: RenderContext) -> None:
    section = context.doc.sections[-1]
    width = section.page_width - section.left_margin - section.right_margin
    paragraph = context.doc.add_paragraph(style=STYLE_NAMES["formula"])
    tabs = paragraph.paragraph_format.tab_stops
    tabs.add_tab_stop(Emu(width // 2), WD_TAB_ALIGNMENT.CENTER)
    tabs.add_tab_stop(Emu(width), WD_TAB_ALIGNMENT.RIGHT)
    paragraph.add_run("\t")
    add_equation(paragraph, block.expression, block.format)
    number = context.plan.number(block)
    if number:
        paragraph.add_run(f"\t({number})")
    if block.explanations:
        paragraph.paragraph_format.keep_with_next = True
    for explanation in block.explanations:
        context.doc.add_paragraph(context.resolve(explanation), style=STYLE_NAMES["body"])
