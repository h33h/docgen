"""Editable inline OMML, centered on its own line with a right-aligned number."""

from docx.enum.text import WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.shared import Cm, Emu, Pt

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


def _prefix_indent(prefix: str, font_size_pt: float, content_width: int) -> Emu:
    label = prefix.rstrip()
    chars = max(len(prefix), len(label) + 1)
    raw_pt = max(font_size_pt * 1.5, chars * font_size_pt * 0.65)
    capped = min(int(Pt(raw_pt)), max(1, int(content_width * 0.4)))
    # Round to exact twips so left_indent and -first_line_indent round-trip identically in OOXML.
    twips = max(1, round(capped / 635))
    return Emu(twips * 635)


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
    if block.punctuation:
        paragraph.add_run(block.punctuation)
    number = context.plan.number(block)
    if number:
        paragraph.add_run(f"\t({number})")
    if block.explanations:
        paragraph.paragraph_format.keep_with_next = True
    prefix_label = block.explanations_prefix.rstrip() if block.explanations_prefix else ""
    indent = None
    if prefix_label:
        resolved = context.config.style_profile.styles.resolved("formula_explanation")
        indent = _prefix_indent(block.explanations_prefix, resolved.font_size_pt or 11.0, width)
    for index, explanation in enumerate(block.explanations):
        line = context.doc.add_paragraph(style=STYLE_NAMES["formula_explanation"])
        if indent is not None:
            line.paragraph_format.left_indent = indent
            if index == 0:
                line.paragraph_format.first_line_indent = Emu(-int(indent))
                line.paragraph_format.tab_stops.add_tab_stop(indent, WD_TAB_ALIGNMENT.LEFT)
                line.add_run(f"{prefix_label}\t")
            else:
                line.paragraph_format.first_line_indent = Cm(0)
        context.inline(
            line,
            explanation,
            markup=block.explanations_markup,
            math=block.explanations_math,
        )
