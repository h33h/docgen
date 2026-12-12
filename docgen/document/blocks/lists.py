"""Bullet and numbered list blocks."""

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm

from docgen.config.document import BulletListBlock, NumberedListBlock
from docgen.document.formatter import STYLE_NAMES

from .base import BlockRendererRegistry, RenderContext


def _numbering_element(tag: str, **attributes):
    element = OxmlElement(f"w:{tag}")
    for name, value in attributes.items():
        element.set(qn(f"w:{name}"), str(value))
    return element


def _numbering_abstract_id(context: RenderContext, number_format: str) -> int:
    numbering = context.doc.part.numbering_part.element
    name = f"docgen-{number_format}"
    for abstract in numbering.findall(qn("w:abstractNum")):
        label = abstract.find(qn("w:name"))
        if label is not None and label.get(qn("w:val")) == name:
            return int(abstract.get(qn("w:abstractNumId")))

    abstract_id = (
        max(
            (int(item.get(qn("w:abstractNumId"))) for item in numbering.findall(qn("w:abstractNum"))),
            default=-1,
        )
        + 1
    )
    abstract = _numbering_element("abstractNum", abstractNumId=abstract_id)
    abstract.append(_numbering_element("multiLevelType", val="multilevel"))
    abstract.append(_numbering_element("name", val=name))
    config = context.config.style_profile.lists
    for level in range(9):
        definition = _numbering_element("lvl", ilvl=level)
        definition.append(_numbering_element("start", val=1))
        definition.append(_numbering_element("numFmt", val=number_format))
        marker = config.bullet if number_format == "bullet" else f"%{level + 1}{config.number_suffix}"
        definition.append(_numbering_element("lvlText", val=marker))
        definition.append(_numbering_element("lvlJc", val="left"))
        properties = _numbering_element("pPr")
        tabs = _numbering_element("tabs")
        indent = Cm(config.indent_cm + config.level_indent_cm * level).twips
        tabs.append(_numbering_element("tab", val="num", pos=indent))
        properties.append(tabs)
        properties.append(_numbering_element("ind", left=indent, hanging=Cm(config.hanging_cm).twips))
        definition.append(properties)
        abstract.append(definition)
    numbering.insert_element_before(abstract, "w:num", "w:numIdMacAtCleanup")
    return abstract_id


def _new_numbering(context: RenderContext, number_format: str, level: int, start: int) -> int:
    numbering = context.doc.part.numbering_part.element
    abstract_id = _numbering_abstract_id(context, number_format)
    number = numbering.add_num(abstract_id)
    override = number.add_lvlOverride(ilvl=level)
    override.add_startOverride(start)
    return int(number.numId)


def _apply_num_id(paragraph, num_id: int, level: int) -> None:
    num_pr = paragraph._p.get_or_add_pPr().get_or_add_numPr()
    num_pr.get_or_add_ilvl().val = level
    num_pr.get_or_add_numId().val = num_id


def _add_list_item(context: RenderContext, text: str, level: int, markup: str | None):
    paragraph = context.doc.add_paragraph(style=STYLE_NAMES["list"])
    profile = context.config.style_profile
    paragraph.paragraph_format.left_indent = Cm(
        profile.lists.indent_cm + profile.lists.level_indent_cm * level
    )
    first_line = profile.styles.list.first_line_indent_cm
    paragraph.paragraph_format.first_line_indent = Cm(
        first_line if first_line is not None else -profile.lists.hanging_cm
    )
    context.inline(paragraph, text, markup=markup)
    return paragraph


@BlockRendererRegistry.register("bullet_list")
def render_bullet_list(block: BulletListBlock, context: RenderContext) -> None:
    num_id = _new_numbering(context, "bullet", block.level, 1)
    for item in block.items:
        paragraph = _add_list_item(context, item, block.level, block.markup)
        _apply_num_id(paragraph, num_id, block.level)


@BlockRendererRegistry.register("numbered_list")
def render_numbered_list(block: NumberedListBlock, context: RenderContext) -> None:
    num_id = _new_numbering(context, "decimal", block.level, block.start)
    for item in block.items:
        paragraph = _add_list_item(context, item, block.level, block.markup)
        _apply_num_id(paragraph, num_id, block.level)
