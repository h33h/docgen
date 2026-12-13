"""Lists of figures, tables, and code listings with Word fields and cached PAGEREF entries."""

from docx.enum.style import WD_STYLE_TYPE

from docgen.config.document import (
    HeadingBlock,
    ListOfFiguresSection,
    ListOfListingsSection,
    ListOfTablesSection,
)
from docgen.document.blocks import BlockRendererRegistry, RenderContext
from docgen.document.fields import begin_field, enable_updates, field_mark

from .base import SectionRendererRegistry
from .toc import _FIELD_STYLE

_TC_FLAGS = {
    "figures": "F",
    "tables": "T",
    "listings": "L",
}


def _render_object_list(section, kind: str, context: RenderContext) -> None:
    if section.title:
        BlockRendererRegistry.render(
            HeadingBlock(
                type="heading",
                text=section.title,
                level=1,
                include_in_toc=section.include_in_toc,
            ),
            context,
        )
    doc = context.doc
    if _FIELD_STYLE not in doc.styles:
        field_style = doc.styles.add_style(_FIELD_STYLE, WD_STYLE_TYPE.CHARACTER)
        field_style.hidden = True
        field_style.quick_style = False
    page = doc.sections[-1]
    paragraph = doc.add_paragraph(style=context.style_name("toc_entry"))
    context.object_lists.append((kind, paragraph, page.page_width - page.left_margin - page.right_margin))
    switches = f"TOC \\f {_TC_FLAGS[kind]} \\h \\z"
    begin_field(paragraph.add_run(style=_FIELD_STYLE), switches)
    paragraph.add_run(style=_FIELD_STYLE)._r.append(field_mark("end"))
    enable_updates(doc)


@SectionRendererRegistry.register("list_of_figures")
def render_list_of_figures(section: ListOfFiguresSection, context: RenderContext) -> None:
    _render_object_list(section, "figures", context)


@SectionRendererRegistry.register("list_of_tables")
def render_list_of_tables(section: ListOfTablesSection, context: RenderContext) -> None:
    _render_object_list(section, "tables", context)


@SectionRendererRegistry.register("list_of_listings")
def render_list_of_listings(section: ListOfListingsSection, context: RenderContext) -> None:
    _render_object_list(section, "listings", context)
