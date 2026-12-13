"""Typed slide layouts rendered with a reusable appearance profile."""

from collections.abc import Iterable
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, PP_PLACEHOLDER
from pptx.enum.text import MSO_VERTICAL_ANCHOR, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.parts.image import Image
from pptx.util import Inches, Pt

from docgen.config.common import Alignment
from docgen.config.math import MathFormat, latex_xml
from docgen.config.presentation_layout import Region, bullet_paragraphs, chrome_regions
from docgen.config.presentation_style import PresentationStyleProfile, SlideBox
from docgen.config.resources import TableResource
from docgen.project.markdown import inline_spans, visible_text

from .charts import add_chart
from .template import select_layout

_ALIGNMENTS = {
    Alignment.LEFT: PP_ALIGN.LEFT,
    Alignment.CENTER: PP_ALIGN.CENTER,
    Alignment.RIGHT: PP_ALIGN.RIGHT,
    Alignment.JUSTIFY: PP_ALIGN.JUSTIFY,
}
_ANCHORS = {
    "top": MSO_VERTICAL_ANCHOR.TOP,
    "middle": MSO_VERTICAL_ANCHOR.MIDDLE,
    "bottom": MSO_VERTICAL_ANCHOR.BOTTOM,
}


_A14_NS = "http://schemas.microsoft.com/office/drawing/2010/main"
_A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
_M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
_MC_NS = "http://schemas.openxmlformats.org/markup-compatibility/2006"
_XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


def _insert_before_end_para(paragraph_element, child) -> None:
    end = paragraph_element.find(f"{{{_A_NS}}}endParaRPr")
    if end is not None:
        paragraph_element.insert(list(paragraph_element).index(end), child)
    else:
        paragraph_element.append(child)


def _color(value: str) -> RGBColor:
    return RGBColor.from_string(value[1:])


def _omath_element(expression: str, math_format: MathFormat) -> etree._Element:
    if math_format == "latex":
        return etree.fromstring(latex_xml(expression))
    omath = etree.Element(f"{{{_M_NS}}}oMath", nsmap={"m": _M_NS})
    run = etree.SubElement(omath, f"{{{_M_NS}}}r")
    text = etree.SubElement(run, f"{{{_M_NS}}}t")
    text.set(_XML_SPACE, "preserve")
    text.text = expression
    return omath


class SlideFactory:
    def __init__(self, presentation: Presentation, profile: PresentationStyleProfile, *, template=False):
        if not isinstance(profile, PresentationStyleProfile):
            raise ValueError("PPTX style profile must be resolved by load_project")
        self.prs, self.profile = presentation, profile
        self.template = template
        self.template_layout: str | None = None
        self.default_layout = select_layout(presentation)
        if not template:
            self.prs.slide_width = Inches(profile.slide_width_inches)
            self.prs.slide_height = Inches(profile.slide_height_inches)

    def _box(self, box: SlideBox) -> tuple[int, int, int, int]:
        return (
            round(box.x * self.prs.slide_width),
            round(box.y * self.prs.slide_height),
            round(box.width * self.prs.slide_width),
            round(box.height * self.prs.slide_height),
        )

    def _blank(self):
        layout = (
            select_layout(self.prs, self.template_layout) if self.template_layout else self.default_layout
        )
        slide = self.prs.slides.add_slide(layout)
        if not self.template:
            slide.background.fill.solid()
            slide.background.fill.fore_color.rgb = _color(self.profile.background_color)
        return slide

    def _format_frame(self, frame) -> None:
        frame.word_wrap = True
        for side in ("left", "right", "top", "bottom"):
            setattr(frame, f"margin_{side}", Inches(self.profile.text_margin_inches))

    def _format_paragraph(self, paragraph, role: str) -> None:
        style = getattr(self.profile.styles, role)
        paragraph.font.name = style.font_name or self.profile.font_name
        paragraph.font.size = Pt(style.font_size_pt)
        paragraph.font.bold, paragraph.font.italic = style.bold, style.italic
        paragraph.font.color.rgb = _color(self.profile.color(role))
        paragraph.alignment = _ALIGNMENTS[style.alignment]
        paragraph.line_spacing = style.line_spacing
        paragraph.space_after = Pt(style.space_after_pt)
        if self.template_layout:
            # Body placeholders inherit the master bullet even for plain text.
            properties = paragraph._p.get_or_add_pPr()
            properties.remove_all("a:buNone", "a:buAutoNum", "a:buChar", "a:buBlip")
            properties.insert_element_before(OxmlElement("a:buNone"), "a:tabLst", "a:defRPr", "a:extLst")

    def _frame(self, slide, box: SlideBox, role: str):
        if self.template_layout:
            if role in {"title", "cover_title", "closing_title"} and slide.shapes.title is not None:
                return slide.shapes.title
            if role in {"body", "cover_details", "closing_subtitle"}:
                kinds = (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT, PP_PLACEHOLDER.SUBTITLE)
                for shape in slide.placeholders:
                    if shape.placeholder_format.type in kinds and shape.has_text_frame and not shape.text:
                        return shape
        return slide.shapes.add_textbox(*self._box(box))

    def _write_text(
        self,
        frame,
        content: str | tuple[str, ...],
        role: str,
        *,
        markup: str | None = None,
        bullet_prefix: str = "",
    ):
        self._format_frame(frame)
        if not markup:
            if isinstance(content, str):
                frame.text = content.replace("\r\n", "\n").replace("\r", "\n")
            else:
                # PowerPoint uses soft breaks inside a paragraph and newlines between paragraphs.
                frame.text = "\n".join(
                    f"{bullet_prefix}{item}".replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\v")
                    for item in content
                )
            for paragraph in frame.paragraphs:
                self._format_paragraph(paragraph, role)
            return

        style = getattr(self.profile.styles, role)
        base_font = style.font_name or self.profile.font_name
        base_color = _color(self.profile.color(role))
        link_color = _color(self.profile.accent_color)
        frame.clear()
        if isinstance(content, str):
            raw_paragraphs = content.replace("\r\n", "\n").replace("\r", "\n").split("\n")
            preserve_soft_breaks = False
        else:
            raw_paragraphs = [
                item.replace("\r\n", "\n").replace("\r", "\n") for item in content
            ]
            preserve_soft_breaks = True

        for p_index, raw in enumerate(raw_paragraphs):
            paragraph = frame.paragraphs[0] if p_index == 0 else frame.add_paragraph()
            self._format_paragraph(paragraph, role)
            if bullet_prefix:
                prefix_run = paragraph.add_run()
                prefix_run.text = bullet_prefix
                prefix_run.font.name = base_font
                prefix_run.font.size = Pt(style.font_size_pt)
                prefix_run.font.bold = style.bold
                prefix_run.font.italic = style.italic
                prefix_run.font.color.rgb = base_color
            lines = raw.split("\n") if preserve_soft_breaks else [raw]
            for line_index, line in enumerate(lines):
                if line_index > 0:
                    _insert_before_end_para(paragraph._p, etree.Element(f"{{{_A_NS}}}br"))
                for span in inline_spans(line, markup):
                    sub_lines = span.text.split("\n")
                    for sub_index, part in enumerate(sub_lines):
                        if sub_index > 0:
                            _insert_before_end_para(paragraph._p, etree.Element(f"{{{_A_NS}}}br"))
                        if not part:
                            continue
                        run = paragraph.add_run()
                        run.text = part
                        run.font.name = "Courier New" if span.code else base_font
                        run.font.size = Pt(style.font_size_pt)
                        run.font.bold = True if span.strong else style.bold
                        run.font.italic = True if span.emphasis else style.italic
                        run.font.color.rgb = link_color if span.href else base_color
                        if span.strike:
                            run._r.get_or_add_rPr().set("strike", "sngStrike")
                        if span.superscript:
                            run._r.get_or_add_rPr().set("baseline", "30000")
                        elif span.subscript:
                            run._r.get_or_add_rPr().set("baseline", "-25000")
                        if span.href:
                            run.hyperlink.address = span.href

    def _textbox(self, slide, text: str, box: SlideBox, role: str, *, markup: str | None = None):
        shape = self._frame(slide, box, role)
        self._write_text(shape.text_frame, text, role, markup=markup)
        return shape

    def _title(self, slide, title: str):
        return self._textbox(slide, title, self.profile.layout.title, "title")

    def formula(self, slide, region: Region):
        if region.placeholder is not None:
            shape = slide.placeholders[region.placeholder]
            geometry = self._box(region.box)
            if (shape.left, shape.top, shape.width, shape.height) != geometry:
                shape.left, shape.top, shape.width, shape.height = geometry
        else:
            shape = slide.shapes.add_textbox(*self._box(region.box))
        frame = shape.text_frame
        frame.clear()
        self._format_frame(frame)
        frame.vertical_anchor = _ANCHORS[region.anchor]
        paragraph = frame.paragraphs[0]
        self._format_paragraph(paragraph, "formula")
        omath = _omath_element(region.value, region.math or "unicode")
        style = self.profile.styles.formula
        font_name = style.font_name or self.profile.font_name
        color_hex = self.profile.color("formula")[1:]
        size_hundredths = str(round(style.font_size_pt * 100))

        def make_rpr():
            rpr = etree.Element(f"{{{_A_NS}}}rPr", lang="en-US", sz=size_hundredths)
            if style.bold:
                rpr.set("b", "1")
            if style.italic:
                rpr.set("i", "1")
            fill = etree.SubElement(rpr, f"{{{_A_NS}}}solidFill")
            etree.SubElement(fill, f"{{{_A_NS}}}srgbClr", val=color_hex)
            etree.SubElement(rpr, f"{{{_A_NS}}}latin", typeface=font_name)
            return rpr

        for m_run in omath.iter(f"{{{_M_NS}}}r"):
            m_rpr = m_run.find(f"{{{_M_NS}}}rPr")
            insert_at = list(m_run).index(m_rpr) + 1 if m_rpr is not None else 0
            m_run.insert(insert_at, make_rpr())

        alt = etree.Element(f"{{{_MC_NS}}}AlternateContent", nsmap={"mc": _MC_NS})
        choice = etree.SubElement(alt, f"{{{_MC_NS}}}Choice", Requires="a14", nsmap={"a14": _A14_NS})
        wrapper = etree.SubElement(choice, f"{{{_A14_NS}}}m")
        math_para = etree.SubElement(wrapper, f"{{{_M_NS}}}oMathPara", nsmap={"m": _M_NS})
        math_para.append(omath)
        fallback = etree.SubElement(alt, f"{{{_MC_NS}}}Fallback")
        fb_run = etree.SubElement(fallback, f"{{{_A_NS}}}r")
        fb_run.append(make_rpr())
        fb_text = etree.SubElement(fb_run, f"{{{_A_NS}}}t")
        fb_text.text = region.value
        _insert_before_end_para(paragraph._p, alt)
        return shape

    def apply_chrome(self, slide, index: int, total: int) -> None:
        for region in chrome_regions(self.profile, index, total):
            if region.role == "logo" and region.image_path is not None:
                self.picture(slide, region.image_path, region.box)
            else:
                shape = slide.shapes.add_textbox(*self._box(region.box))
                self._write_text(shape.text_frame, region.content, region.role)
                shape.text_frame.vertical_anchor = _ANCHORS[region.anchor]

    def label(self, slide, region: Region):
        if region.role == "rule":
            shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, *self._box(region.box))
            shape.fill.solid()
            shape.fill.fore_color.rgb = _color(region.value)
            shape.line.fill.background()
            shape.shadow.inherit = False
            # Impress still honors the theme effect when the local effect list is empty.
            for effect in shape.element.xpath("p:style/a:effectRef"):
                effect.set("idx", "0")
            return
        if region.role == "formula":
            self.formula(slide, region)
            return
        if region.placeholder is not None:
            shape = slide.placeholders[region.placeholder]
            geometry = self._box(region.box)
            if (shape.left, shape.top, shape.width, shape.height) != geometry:
                shape.left, shape.top, shape.width, shape.height = geometry
        else:
            shape = slide.shapes.add_textbox(*self._box(region.box))
        self._write_text(
            shape.text_frame,
            region.content,
            region.role,
            markup=region.markup,
            bullet_prefix=region.bullet_prefix,
        )
        shape.text_frame.vertical_anchor = _ANCHORS[region.anchor]

    def _items(self, slide, items: Iterable[str], box: SlideBox, *, slot=False, markup: str | None = None):
        shape = slide.shapes.add_textbox(*self._box(box)) if slot else self._frame(slide, box, "body")
        self._write_text(
            shape.text_frame,
            tuple(items),
            "bullets",
            markup=markup,
            bullet_prefix=f"{self.profile.bullet} ",
        )
        return shape

    def add_title_slide(self, title, subtitle=None, author=None, lines=()):
        slide = self._blank()
        self._textbox(slide, title, self.profile.layout.cover_title, "cover_title")
        details = [value for value in (subtitle, author, *lines) if value]
        if details:
            self._textbox(slide, "\n".join(details), self.profile.layout.cover_details, "cover_details")
        return slide

    def add_contents_slide(self, title, items):
        return self.add_bullets_slide(title, items)

    def add_text_slide(self, title, text, subtitle=None, *, markup: str | None = None):
        slide = self._blank()
        self._title(slide, title)
        layout = self.profile.layout
        if subtitle:
            self._textbox(slide, subtitle, layout.subtitle, "subtitle")
        self._textbox(
            slide,
            text,
            layout.content_with_subtitle if subtitle else layout.content,
            "body",
            markup=markup,
        )
        return slide

    def add_bullets_slide(self, title, items, subtitle=None, *, markup: str | None = None):
        slide = self._blank()
        self._title(slide, title)
        layout = self.profile.layout
        if subtitle:
            self._textbox(slide, subtitle, layout.subtitle, "subtitle")
        self._items(
            slide, items, layout.content_with_subtitle if subtitle else layout.content, markup=markup
        )
        return slide

    def add_two_column_slide(
        self, title, left, right, left_title=None, right_title=None, *, markup: str | None = None
    ):
        slide = self._blank()
        self._title(slide, title)
        layout = self.profile.layout
        columns = layout.columns(bool(left_title or right_title))
        for name, items, heading in (("left", left, left_title), ("right", right, right_title)):
            box = columns[name]
            if heading:
                title_box = SlideBox(
                    x=box.x, y=layout.content.y, width=box.width, height=layout.column_title_height
                )
                self._textbox(slide, heading, title_box, "column_title")
            self._items(slide, items, box, slot=True, markup=markup)
        return slide

    def add_table_slide(self, title, table_resource: TableResource):
        slide = self._blank()
        self._title(slide, title)
        self.table(slide, table_resource, self.profile.layout.content)
        return slide

    def table(self, slide, table_resource: TableResource, box: SlideBox):
        has_header = table_resource.headers is not None
        values = ([table_resource.headers] if has_header else []) + table_resource.rows
        columns = len(values[0])
        geometry = self._box(box)
        shape = slide.shapes.add_table(len(values), columns, *geometry)
        shape.table.first_row = has_header
        shape.table.horz_banding = False
        for merge in table_resource.merges:
            origin = shape.table.cell(merge.row, merge.column)
            target = shape.table.cell(
                merge.row + merge.row_span - 1,
                merge.column + merge.column_span - 1,
            )
            origin.merge(target)
        if table_resource.column_widths_cm is not None:
            maximum = max(table_resource.column_widths_cm)
            weights = [value / maximum for value in table_resource.column_widths_cm]
            total, assigned = sum(weights), 0
            for index, weight in enumerate(weights):
                remaining_cols = columns - 1 - index
                if remaining_cols > 0:
                    max_allowed = max(1, geometry[2] - assigned - remaining_cols)
                    width = max(1, min(round(geometry[2] * weight / total), max_allowed))
                else:
                    width = max(1, geometry[2] - assigned)
                shape.table.columns[index].width = width
                assigned += width
        for row_index, row in enumerate(values):
            for column_index, value in enumerate(row):
                cell = shape.table.cell(row_index, column_index)
                if cell.is_spanned:
                    continue
                plain = visible_text(value, table_resource.markup, table_resource.math)
                cell.text = plain.replace("\r\n", "\n").replace("\r", "\n")
                header = row_index == 0 and has_header
                cell.fill.solid()
                cell.fill.fore_color.rgb = _color(
                    self.profile.table_header_fill_color if header else self.profile.table_cell_fill_color
                )
                for side in ("left", "right", "top", "bottom"):
                    setattr(cell, f"margin_{side}", Inches(self.profile.text_margin_inches))
                self._format_frame(cell.text_frame)
                for paragraph in cell.text_frame.paragraphs:
                    self._format_paragraph(paragraph, "table_header" if header else "table_cell")
        return shape

    def add_composition_slide(self, title):
        slide = self._blank()
        if title:
            self._title(slide, title)
        return slide

    def add_figure_slide(self, title, image_path: Path, caption=None):
        slide = self.add_composition_slide(title)
        self.picture(slide, image_path, self.profile.layout.content)
        if caption:
            self._textbox(slide, caption, self.profile.layout.caption, "caption")
        return slide

    def add_chart_slide(self, title, resource, caption=None):
        slide = self.add_composition_slide(title)
        self.chart(slide, resource, self.profile.layout.content)
        if caption:
            self._textbox(slide, caption, self.profile.layout.caption, "caption")
        return slide

    def chart(self, slide, resource, box: SlideBox):
        return add_chart(slide, self._box(box), resource)

    def picture(self, slide, image_path: Path, box: SlideBox):
        image_width, image_height = Image.from_file(str(image_path)).size
        left, top, box_width, box_height = self._box(box)
        scale = min(box_width / image_width, box_height / image_height)
        width, height = round(image_width * scale), round(image_height * scale)
        return slide.shapes.add_picture(
            str(image_path),
            left + (box_width - width) // 2,
            top + (box_height - height) // 2,
            width=width,
            height=height,
        )

    def add_sources_slide(self, title, items):
        return self.add_bullets_slide(title, items)

    def add_thanks_slide(self, title, subtitle=None):
        slide = self._blank()
        self._textbox(slide, title, self.profile.layout.closing_title, "closing_title")
        if subtitle:
            self._textbox(slide, subtitle, self.profile.layout.closing_subtitle, "closing_subtitle")
        return slide
