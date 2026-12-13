"""Word TOC field with cached entries and layout-aware page references."""

from pathlib import Path

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.text.paragraph import Paragraph
from docx.shared import Cm, Emu

from docgen.config.document import HeadingBlock, TocSection
from docgen.document.blocks import BlockRendererRegistry, RenderContext
from docgen.document.fields import begin_field, bookmark, enable_updates, field_mark

from .base import SectionRendererRegistry

_FIELD_STYLE = "DocgenTOCField"


@SectionRendererRegistry.register("toc")
def render_toc(section: TocSection, context: RenderContext) -> None:
    if section.title:
        BlockRendererRegistry.render(
            HeadingBlock(type="heading", text=section.title, level=1, include_in_toc=False),
            context,
        )
    doc = context.doc
    if _FIELD_STYLE not in doc.styles:
        field_style = doc.styles.add_style(_FIELD_STYLE, WD_STYLE_TYPE.CHARACTER)
        field_style.hidden = True
        field_style.quick_style = False
    page = doc.sections[-1]
    paragraph = doc.add_paragraph(style=context.style_name("toc_entry"))
    context.contents.append((section, paragraph, page.page_width - page.left_margin - page.right_margin))
    switches = f'TOC \\o "{section.min_level}-{section.max_level}" \\h \\z \\u'
    if context.config.numbering.appendix_in_toc:
        switches += " \\f C"
    begin_field(paragraph.add_run(style=_FIELD_STYLE), switches)
    paragraph.add_run(style=_FIELD_STYLE)._r.append(field_mark("end"))
    enable_updates(doc)


def populate_contents(context: RenderContext) -> None:
    if (
        not context.contents
        and not context.page_references
        and not context.object_lists
        and not context.used_bookmarks
    ):
        return
    root = context.doc._element
    ids = root.xpath(".//w:bookmarkStart/@w:id")
    names = set(root.xpath(".//w:bookmarkStart/@w:name"))
    next_id = max(map(int, ids), default=0) + 1
    if context.page_references:
        while f"_DocgenHeading{next_id}" in names:
            next_id += 1
        last = Paragraph(root.body.xpath(".//w:p")[-1], context.doc)
        name = bookmark(last, next_id)
        names.add(name)
        for ref in context.page_references:
            ref.text = f" PAGEREF {name} "
        next_id += 1
    bookmarks = {}
    for toc, paragraph, width in context.contents:
        end = paragraph.runs[-1]._r
        first = True
        for level, heading, label in context.headings:
            if not toc.min_level <= level <= toc.max_level:
                continue
            if heading not in bookmarks:
                while f"_DocgenHeading{next_id}" in names:
                    next_id += 1
                bm = bookmark(heading, next_id)
                bookmarks[heading] = bm
                names.add(bm)
                next_id += 1
            if not first:
                following = context.doc.add_paragraph(style=context.style_name("toc_entry"))
                paragraph._p.addnext(following._p)
                paragraph = following
            first = False
            fmt = paragraph.paragraph_format
            fmt.left_indent = Cm((level - toc.min_level) * 0.6)
            fmt.tab_stops.add_tab_stop(Emu(width), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
            paragraph.add_run((label or heading.text) + "\t")
            begin_field(paragraph.add_run(), f" PAGEREF {bookmarks[heading]} \\h ")
            paragraph.add_run()._r.append(field_mark("end"))
        paragraph._p.append(end)
    for kind, paragraph, width in context.object_lists:
        end = paragraph.runs[-1]._r
        first = True
        for target_para, label in context.list_entries.get(kind, ()):
            if target_para not in bookmarks:
                while f"_DocgenObj{next_id}" in names:
                    next_id += 1
                bm = bookmark(target_para, next_id, name=f"_DocgenObj{next_id}")
                bookmarks[target_para] = bm
                names.add(bm)
                next_id += 1
            if not first:
                following = context.doc.add_paragraph(style=context.style_name("toc_entry"))
                paragraph._p.addnext(following._p)
                paragraph = following
            first = False
            fmt = paragraph.paragraph_format
            fmt.tab_stops.add_tab_stop(Emu(width), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
            paragraph.add_run(label + "\t")
            begin_field(paragraph.add_run(), f" PAGEREF {bookmarks[target_para]} \\h ")
            paragraph.add_run()._r.append(field_mark("end"))
        paragraph._p.append(end)
    for key in sorted(context.used_bookmarks):
        target_para = context.target_paragraphs.get(key)
        if target_para is None:
            continue
        bm_name = context.plan.bookmark_name(key)
        if bm_name not in names:
            bookmark(target_para, next_id, name=bm_name)
            names.add(bm_name)
            next_id += 1


def prepare_for_pdf(source: Path, destination: Path) -> None:
    """Expose the nested PAGEREF fields to LibreOffice in a temporary PDF input."""
    if source.resolve() == destination.resolve():
        raise ValueError("PDF conversion requires a separate DOCX copy")
    doc = Document(source)
    for run in doc._element.xpath(f'.//w:r[w:rPr/w:rStyle[@w:val="{_FIELD_STYLE}"]][w:fldChar]'):
        run.getparent().remove(run)
    doc.save(destination)
