"""Typed slide layouts rendered with a reusable appearance profile."""

from collections.abc import Iterable
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, PP_PLACEHOLDER
from pptx.enum.text import MSO_VERTICAL_ANCHOR, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.parts.image import Image
from pptx.util import Inches, Pt

from docgen.config.common import Alignment
from docgen.config.presentation_layout import Region, bullet_paragraphs
from docgen.config.presentation_style import PresentationStyleProfile, SlideBox
from docgen.config.resources import TableResource
from docgen.project.markdown import visible_text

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


def _color(value: str) -> RGBColor:
    return RGBColor.from_string(value[1:])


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

    def _write_text(self, frame, content: str | tuple[str, ...], role: str):
        self._format_frame(frame)
        if isinstance(content, str):
            frame.text = content.replace("\r\n", "\n").replace("\r", "\n")
        else:
            # PowerPoint uses soft breaks inside a paragraph and newlines between paragraphs.
            frame.text = "\n".join(
                item.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\v") for item in content
            )
        for paragraph in frame.paragraphs:
            self._format_paragraph(paragraph, role)

    def _textbox(self, slide, text: str, box: SlideBox, role: str):
        shape = self._frame(slide, box, role)
        self._write_text(shape.text_frame, text, role)
        return shape

    def _title(self, slide, title: str):
        return self._textbox(slide, title, self.profile.layout.title, "title")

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
        if region.placeholder is not None:
            shape = slide.placeholders[region.placeholder]
            geometry = self._box(region.box)
            if (shape.left, shape.top, shape.width, shape.height) != geometry:
                shape.left, shape.top, shape.width, shape.height = geometry
        else:
            shape = slide.shapes.add_textbox(*self._box(region.box))
        self._write_text(shape.text_frame, region.content, region.role)
        shape.text_frame.vertical_anchor = _ANCHORS[region.anchor]

    def _items(self, slide, items: Iterable[str], box: SlideBox, *, slot=False):
        shape = slide.shapes.add_textbox(*self._box(box)) if slot else self._frame(slide, box, "body")
        self._write_text(shape.text_frame, bullet_paragraphs(self.profile, items), "bullets")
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

    def add_text_slide(self, title, text, subtitle=None):
        slide = self._blank()
        self._title(slide, title)
        layout = self.profile.layout
        if subtitle:
            self._textbox(slide, subtitle, layout.subtitle, "subtitle")
        self._textbox(slide, text, layout.content_with_subtitle if subtitle else layout.content, "body")
        return slide

    def add_bullets_slide(self, title, items, subtitle=None):
        slide = self._blank()
        self._title(slide, title)
        layout = self.profile.layout
        if subtitle:
            self._textbox(slide, subtitle, layout.subtitle, "subtitle")
        self._items(slide, items, layout.content_with_subtitle if subtitle else layout.content)
        return slide

    def add_two_column_slide(self, title, left, right, left_title=None, right_title=None):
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
            self._items(slide, items, box, slot=True)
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
                plain = visible_text(value, table_resource.markup)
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
