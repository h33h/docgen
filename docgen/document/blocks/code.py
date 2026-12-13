"""Code / listing block renderer."""

from __future__ import annotations

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import RGBColor

from docgen.config.document import CodeBlock
from docgen.document.code import code_parts
from docgen.document.formatter import STYLE_NAMES
from docgen.highlight import LINE_NUMBER_COLORS, highlight_lines

from .base import BlockRendererRegistry, RenderContext


def _apply_code_box(paragraph, code_style) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    has_border = code_style.border_color is not None
    has_bg = code_style.background_color is not None
    if has_border or (has_bg and code_style.padding_cm > 0):
        existing_bdr = p_pr.find(qn("w:pBdr"))
        if existing_bdr is not None:
            p_pr.remove(existing_bdr)
        p_bdr = OxmlElement("w:pBdr")
        sz = str(max(1, round(code_style.border_width_pt * 8))) if has_border else "0"
        space_pt = str(max(1, min(31, round(code_style.padding_cm * 72 / 2.54))))
        color = code_style.border_color[1:] if has_border else "auto"
        val = "single" if has_border else "none"
        for side in ("top", "left", "bottom", "right"):
            edge = OxmlElement(f"w:{side}")
            edge.set(qn("w:val"), val)
            edge.set(qn("w:sz"), sz)
            edge.set(qn("w:space"), space_pt)
            edge.set(qn("w:color"), color)
            p_bdr.append(edge)
        p_pr.insert_element_before(
            p_bdr, "w:shd", "w:tabs", "w:suppressAutoHyphens", "w:spacing", "w:ind", "w:jc", "w:outlineLvl", "w:rPr"
        )
    if has_bg:
        existing_shd = p_pr.find(qn("w:shd"))
        if existing_shd is not None:
            p_pr.remove(existing_shd)
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:fill"), code_style.background_color[1:])
        p_pr.insert_element_before(
            shd, "w:tabs", "w:suppressAutoHyphens", "w:spacing", "w:ind", "w:jc", "w:outlineLvl", "w:rPr"
        )


@BlockRendererRegistry.register("code")
def render_code(block: CodeBlock, context: RenderContext) -> None:
    code_style = context.config.style_profile.code
    raw_all = block.lines()
    highlighted_all = (
        highlight_lines(
            raw_all,
            block.language,
            theme=code_style.syntax_theme,
            enabled=code_style.syntax_highlight,
        )
        if code_style.syntax_highlight and block.language and raw_all
        else None
    )
    has_styling = bool(
        highlighted_all
        and any(tok.color or tok.bold or tok.italic for row in highlighted_all for tok in row)
    )
    line_num_color = LINE_NUMBER_COLORS[code_style.syntax_theme]

    for part in code_parts(block, context.plan):
        has_caption = bool(part.caption)
        caption = None
        if has_caption:
            caption = context.doc.add_paragraph(style=STYLE_NAMES["listing_caption"])
            context.inline(caption, part.caption)
            if part.continued:
                caption.paragraph_format.page_break_before = True
            else:
                list_label = context.resolve(context.plan.strip_pagerefs(part.caption))
                context.record_list_entry("listings", caption, list_label)
        paragraph = context.doc.add_paragraph(style=STYLE_NAMES["code"])
        if not part.continued:
            context.register_node(block, caption if caption is not None else paragraph)
        if part.continued and not has_caption:
            paragraph.paragraph_format.page_break_before = True
        _apply_code_box(paragraph, code_style)
        if not part.lines:
            continue
        if not has_styling or highlighted_all is None:
            paragraph.add_run("\n".join(part.lines))
            continue
        start_idx = part.start_line - 1
        part_tokens = highlighted_all[start_idx : start_idx + len(part.lines)]
        for offset, tokens in enumerate(part_tokens):
            if offset > 0:
                paragraph.add_run("\n")
            if block.line_numbers:
                prefix_run = paragraph.add_run(f"{part.start_line + offset:>{part.line_number_width}}  ")
                if line_num_color:
                    prefix_run.font.color.rgb = RGBColor.from_string(line_num_color[1:])
            for tok in tokens:
                run = paragraph.add_run(tok.text)
                if tok.color:
                    run.font.color.rgb = RGBColor.from_string(tok.color[1:])
                if tok.bold:
                    run.bold = True
                if tok.italic:
                    run.italic = True
