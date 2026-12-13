"""Blockquote and callout / admonition block renderers."""

from __future__ import annotations

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, RGBColor

from docgen.config.document import BlockquoteBlock, CalloutBlock
from docgen.document.formatter import STYLE_NAMES

from .base import BlockRendererRegistry, RenderContext


def _apply_box_decorations(
    paragraph,
    *,
    indent_cm: float,
    border_color: str,
    border_width_pt: float,
    background_color: str | None,
    padding_cm: float,
    preserve_existing_indent: bool = False,
) -> None:
    if preserve_existing_indent and paragraph.paragraph_format.left_indent is not None:
        paragraph.paragraph_format.left_indent = paragraph.paragraph_format.left_indent + Cm(indent_cm)
    else:
        paragraph.paragraph_format.left_indent = Cm(indent_cm)

    p_pr = paragraph._p.get_or_add_pPr()
    existing_bdr = p_pr.find(qn("w:pBdr"))
    if existing_bdr is not None:
        p_pr.remove(existing_bdr)
    p_bdr = OxmlElement("w:pBdr")
    space_pt = str(max(1, round(padding_cm * 72 / 2.54)))
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), str(max(1, round(border_width_pt * 8))))
    left.set(qn("w:space"), space_pt)
    left.set(qn("w:color"), border_color[1:])
    p_bdr.append(left)
    for side in ("top", "bottom", "right"):
        edge = OxmlElement(f"w:{side}")
        edge.set(qn("w:val"), "none")
        edge.set(qn("w:sz"), "0")
        edge.set(qn("w:space"), space_pt)
        edge.set(qn("w:color"), "auto")
        p_bdr.append(edge)
    p_pr.insert_element_before(p_bdr, "w:shd", "w:tabs", "w:spacing", "w:ind", "w:jc")

    if background_color is not None and p_pr.find(qn("w:shd")) is None:
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:fill"), background_color[1:])
        p_pr.insert_element_before(shd, "w:tabs", "w:spacing", "w:ind", "w:jc")


@BlockRendererRegistry.register("blockquote")
def render_blockquote(block: BlockquoteBlock, context: RenderContext) -> None:
    style = context.config.style_profile.blockquote
    paragraph = context.doc.add_paragraph(style=STYLE_NAMES["blockquote"])
    _apply_box_decorations(
        paragraph,
        indent_cm=style.indent_cm,
        border_color=style.border_color,
        border_width_pt=style.border_width_pt,
        background_color=style.background_color,
        padding_cm=style.padding_cm,
    )
    context.inline(paragraph, block.text, markup=block.markup, math=block.math)
    if block.attribution:
        paragraph.paragraph_format.keep_with_next = True
        attr = context.doc.add_paragraph(style=STYLE_NAMES["blockquote_attribution"])
        _apply_box_decorations(
            attr,
            indent_cm=style.indent_cm,
            border_color=style.border_color,
            border_width_pt=style.border_width_pt,
            background_color=style.background_color,
            padding_cm=style.padding_cm,
        )
        context.inline(attr, block.attribution, markup=block.markup, math=block.math)


@BlockRendererRegistry.register("callout")
def render_callout(block: CalloutBlock, context: RenderContext) -> None:
    callout_style = context.config.style_profile.callout
    variant = callout_style.for_variant(block.variant)
    indent = callout_style.indent_cm + callout_style.padding_cm

    title_text = block.resolved_title()
    if title_text:
        title_para = context.doc.add_paragraph(style=STYLE_NAMES["callout_title"])
        _apply_box_decorations(
            title_para,
            indent_cm=indent,
            border_color=variant.border_color,
            border_width_pt=callout_style.border_width_pt,
            background_color=variant.background_color,
            padding_cm=callout_style.padding_cm,
        )
        context.inline(title_para, title_text, markup=block.markup)
        if variant.title_color:
            rgb = RGBColor.from_string(variant.title_color[1:])
            for run in title_para.runs:
                if run.font.color.rgb is None:
                    run.font.color.rgb = rgb

    if block.text is not None:
        body = context.doc.add_paragraph(style=STYLE_NAMES["callout"])
        _apply_box_decorations(
            body,
            indent_cm=indent,
            border_color=variant.border_color,
            border_width_pt=callout_style.border_width_pt,
            background_color=variant.background_color,
            padding_cm=callout_style.padding_cm,
        )
        context.inline(body, block.text, markup=block.markup, math=block.math)
    elif block.content:
        start = len(context.doc.paragraphs)
        for child in block.content:
            BlockRendererRegistry.render(child, context)
        for child_para in context.doc.paragraphs[start:]:
            _apply_box_decorations(
                child_para,
                indent_cm=indent,
                border_color=variant.border_color,
                border_width_pt=callout_style.border_width_pt,
                background_color=variant.background_color,
                padding_cm=callout_style.padding_cm,
                preserve_existing_indent=True,
            )
