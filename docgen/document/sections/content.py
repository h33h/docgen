"""Generic content section."""

from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from docgen.config.document import ContentSection, HeadingBlock
from docgen.document.blocks import BlockRendererRegistry, RenderContext
from docgen.document.fields import field_mark
from docgen.document.formatter import STYLE_NAMES

from .base import SectionRendererRegistry


def _add_tc_field(paragraph, text: str, level: int) -> None:
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    run = paragraph.add_run()
    instruction = OxmlElement("w:instrText")
    instruction.set(qn("xml:space"), "preserve")
    instruction.text = f' TC "{escaped}" \\l {level} '
    run._r.extend((field_mark("begin"), instruction, field_mark("end")))


@SectionRendererRegistry.register("content")
def render_content(section: ContentSection, context: RenderContext) -> None:
    if section.title:
        title = section.title
        number = context.plan.number(section)
        appendix_label = None
        leading_paragraphs = []
        if number and section.role == "appendix":
            appendix_label = f"{context.config.numbering.appendix_label} {number}".strip()
            leading_paragraphs.append(
                context.doc.add_paragraph(appendix_label, style=STYLE_NAMES["appendix_label"])
            )
        if section.appendix_status:
            status_para = context.doc.add_paragraph(style=STYLE_NAMES["appendix_label"])
            context.inline(status_para, section.appendix_status)
            leading_paragraphs.append(status_para)
        heading_breaks = bool(
            leading_paragraphs
            and context.config.style_profile.styles.resolved(f"heading_{section.level}").page_break_before
        )
        if heading_breaks:
            leading_paragraphs[0].paragraph_format.page_break_before = True
        if number and section.role != "appendix":
            prefix = context.plan.heading_prefix(section)
            title = f"{prefix} {title}"
        use_tc = bool(appendix_label and section.include_in_toc and context.config.numbering.appendix_in_toc)
        BlockRendererRegistry.render(
            HeadingBlock(
                type="heading",
                text=title,
                level=section.level,
                alignment=section.title_alignment,
                include_in_toc=section.include_in_toc and not use_tc,
            ),
            context,
        )
        if heading_breaks:
            context.doc.paragraphs[-1].paragraph_format.page_break_before = False
        if use_tc:
            heading = context.doc.paragraphs[-1]
            toc_text = f"{appendix_label} {heading.text}".strip()
            _add_tc_field(heading, toc_text, section.level)
            context.headings.append((section.level, heading, toc_text))
    elif section.appendix_status:
        status_para = context.doc.add_paragraph(style=STYLE_NAMES["appendix_label"])
        context.inline(status_para, section.appendix_status)
    for block in section.content or []:
        BlockRendererRegistry.render(block, context)
