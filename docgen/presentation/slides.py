"""Typed slide layouts rendered with a reusable appearance profile."""

from collections.abc import Iterable, Sequence
from pathlib import Path
from tempfile import TemporaryDirectory

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, PP_PLACEHOLDER
from pptx.enum.text import MSO_VERTICAL_ANCHOR, PP_ALIGN
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.package import Part
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.parts.image import Image
from pptx.util import Inches, Pt

from docgen.config.common import Alignment
from docgen.config.math import MathFormat, latex_xml
from docgen.config.presentation import (
    ListItemInput,
    ListStyle,
    flatten_list_items,
    list_item_prefixes,
)
from docgen.config.presentation_layout import Region, bullet_paragraphs, chrome_regions
from docgen.config.presentation_style import PresentationStyleProfile, SlideBox
from docgen.config.resources import TableResource
from docgen.config.svg import ASVG_NS, ASVG_URI, SVG_CONTENT_TYPE, rasterize_svg_to_png, validate_svg
from docgen.highlight import LINE_NUMBER_COLORS, highlight_lines
from docgen.project.markdown import inline_spans, paragraph_inline_chunks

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
_INDENT_EMU_PER_LEVEL = round(0.35 * 914400)


def _insert_before_end_para(paragraph_element, child) -> None:
    end = paragraph_element.find(f"{{{_A_NS}}}endParaRPr")
    if end is not None:
        paragraph_element.insert(list(paragraph_element).index(end), child)
    else:
        paragraph_element.append(child)


def _color(value: str) -> RGBColor:
    return RGBColor.from_string(value[1:])


def _clear_shape_shadow(shape) -> None:
    shape.shadow.inherit = False
    # Impress still honors the theme effect when the local effect list is empty.
    for effect in shape.element.xpath("p:style/a:effectRef"):
        effect.set("idx", "0")


def _omath_element(expression: str, math_format: MathFormat) -> etree._Element:
    if math_format == "latex":
        return etree.fromstring(latex_xml(expression))
    omath = etree.Element(f"{{{_M_NS}}}oMath", nsmap={"m": _M_NS})
    run = etree.SubElement(omath, f"{{{_M_NS}}}r")
    text = etree.SubElement(run, f"{{{_M_NS}}}t")
    text.set(_XML_SPACE, "preserve")
    text.text = expression
    return omath


def _make_math_rpr(font_name: str, color_hex: str, size_pt: float, *, bold: bool = False, italic: bool = False):
    rpr = etree.Element(f"{{{_A_NS}}}rPr", lang="en-US", sz=str(round(size_pt * 100)))
    if bold:
        rpr.set("b", "1")
    if italic:
        rpr.set("i", "1")
    fill = etree.SubElement(rpr, f"{{{_A_NS}}}solidFill")
    etree.SubElement(fill, f"{{{_A_NS}}}srgbClr", val=color_hex)
    etree.SubElement(rpr, f"{{{_A_NS}}}latin", typeface=font_name)
    return rpr


def _append_omath_alt(paragraph, expression: str, math_format: MathFormat, font_name: str, color_hex: str, size_pt: float, *, bold: bool = False, italic: bool = False, display_para: bool = True) -> None:
    omath = _omath_element(expression, math_format)
    for m_run in omath.iter(f"{{{_M_NS}}}r"):
        m_rpr = m_run.find(f"{{{_M_NS}}}rPr")
        insert_at = list(m_run).index(m_rpr) + 1 if m_rpr is not None else 0
        m_run.insert(insert_at, _make_math_rpr(font_name, color_hex, size_pt, bold=bold, italic=italic))

    alt = etree.Element(f"{{{_MC_NS}}}AlternateContent", nsmap={"mc": _MC_NS})
    choice = etree.SubElement(alt, f"{{{_MC_NS}}}Choice", Requires="a14", nsmap={"a14": _A14_NS})
    wrapper = etree.SubElement(choice, f"{{{_A14_NS}}}m")
    if display_para:
        math_para = etree.SubElement(wrapper, f"{{{_M_NS}}}oMathPara", nsmap={"m": _M_NS})
        math_para.append(omath)
    else:
        wrapper.append(omath)
    fallback = etree.SubElement(alt, f"{{{_MC_NS}}}Fallback")
    fb_run = etree.SubElement(fallback, f"{{{_A_NS}}}r")
    fb_run.append(_make_math_rpr(font_name, color_hex, size_pt, bold=bold, italic=italic))
    fb_text = etree.SubElement(fb_run, f"{{{_A_NS}}}t")
    fb_text.text = expression
    _insert_before_end_para(paragraph._p, alt)


class SlideFactory:
    def __init__(self, presentation: Presentation, profile: PresentationStyleProfile, *, template=False):
        if not isinstance(profile, PresentationStyleProfile):
            raise ValueError("PPTX style profile must be resolved by load_project")
        self.prs = presentation
        self.profile = profile
        self.active_profile = profile
        self.explicit_background = False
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
        if (
            not self.template
            or self.explicit_background
            or self.active_profile.background_color != self.profile.background_color
        ):
            slide.background.fill.solid()
            slide.background.fill.fore_color.rgb = _color(self.active_profile.background_color)
        return slide

    def _format_frame(self, frame) -> None:
        frame.word_wrap = True
        for side in ("left", "right", "top", "bottom"):
            setattr(frame, f"margin_{side}", Inches(self.active_profile.text_margin_inches))

    def _format_paragraph(self, paragraph, role: str, *, alignment: Alignment | None = None, level: int = 0) -> None:
        prof = self.active_profile
        style = getattr(prof.styles, role)
        paragraph.font.name = style.font_name or prof.font_name
        paragraph.font.size = Pt(style.font_size_pt)
        paragraph.font.bold, paragraph.font.italic = style.bold, style.italic
        paragraph.font.color.rgb = _color(prof.color(role))
        paragraph.alignment = _ALIGNMENTS[alignment or style.alignment]
        paragraph.line_spacing = style.line_spacing
        paragraph.space_after = Pt(style.space_after_pt)
        if level > 0:
            paragraph.level = level
            p_pr = paragraph._p.get_or_add_pPr()
            p_pr.set("marL", str(level * _INDENT_EMU_PER_LEVEL))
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

    def _append_span_runs(
        self,
        paragraph,
        span,
        base_font: str,
        base_color: RGBColor,
        link_color: RGBColor,
        style,
        *,
        text: str | None = None,
    ) -> None:
        sub_lines = (span.text if text is None else text).split("\n")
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

    def _write_text(
        self,
        frame,
        content: str | tuple[str, ...],
        role: str,
        *,
        markup: str | None = None,
        math: MathFormat | None = None,
        bullet_prefix: str = "",
        prefixes: Sequence[str] = (),
        levels: Sequence[int] = (),
        alignment: Alignment | None = None,
    ):
        prof = self.active_profile
        self._format_frame(frame)
        if not markup and not math:
            if isinstance(content, str):
                frame.text = content.replace("\r\n", "\n").replace("\r", "\n")
                for paragraph in frame.paragraphs:
                    self._format_paragraph(paragraph, role, alignment=alignment)
                return
            frame.clear()
            for p_index, item in enumerate(content):
                paragraph = frame.paragraphs[0] if p_index == 0 else frame.add_paragraph()
                lvl = levels[p_index] if p_index < len(levels) else 0
                prefix = prefixes[p_index] if p_index < len(prefixes) else bullet_prefix
                self._format_paragraph(paragraph, role, alignment=alignment, level=lvl)
                normalized = f"{prefix}{item}".replace("\r\n", "\n").replace("\r", "\n")
                lines = normalized.split("\n")
                for line_idx, line in enumerate(lines):
                    if line_idx > 0:
                        _insert_before_end_para(paragraph._p, etree.Element(f"{{{_A_NS}}}br"))
                    if line:
                        run = paragraph.add_run()
                        run.text = line
            return

        style = getattr(prof.styles, role)
        base_font = style.font_name or prof.font_name
        base_color_hex = prof.color(role)
        base_color = _color(base_color_hex)
        link_color = _color(prof.accent_color)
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
            lvl = levels[p_index] if p_index < len(levels) else 0
            prefix = prefixes[p_index] if p_index < len(prefixes) else bullet_prefix
            self._format_paragraph(paragraph, role, alignment=alignment, level=lvl)
            if prefix:
                prefix_run = paragraph.add_run()
                prefix_run.text = prefix
                prefix_run.font.name = base_font
                prefix_run.font.size = Pt(style.font_size_pt)
                prefix_run.font.bold = style.bold
                prefix_run.font.italic = style.italic
                prefix_run.font.color.rgb = base_color
            lines = raw.split("\n") if preserve_soft_breaks else [raw]
            for line_index, line in enumerate(lines):
                if line_index > 0:
                    _insert_before_end_para(paragraph._p, etree.Element(f"{{{_A_NS}}}br"))
                if math:
                    for kind, value, span in paragraph_inline_chunks(line, markup, math):
                        if kind == "math":
                            _append_omath_alt(
                                paragraph,
                                value,
                                math,
                                base_font,
                                base_color_hex[1:],
                                style.font_size_pt,
                                bold=style.bold,
                                italic=style.italic,
                                display_para=False,
                            )
                        elif span is not None:
                            self._append_span_runs(
                                paragraph, span, base_font, base_color, link_color, style, text=value
                            )
                        elif value:
                            run = paragraph.add_run()
                            run.text = value
                            run.font.name = base_font
                            run.font.size = Pt(style.font_size_pt)
                            run.font.bold = style.bold
                            run.font.italic = style.italic
                            run.font.color.rgb = base_color
                else:
                    for span in inline_spans(line, markup):
                        self._append_span_runs(paragraph, span, base_font, base_color, link_color, style)

    def _textbox(self, slide, text: str, box: SlideBox, role: str, *, markup: str | None = None):
        shape = self._frame(slide, box, role)
        self._write_text(shape.text_frame, text, role, markup=markup)
        return shape

    def _title(self, slide, title: str):
        return self._textbox(slide, title, self.active_profile.layout.title, "title")

    def _rect(self, slide, box: SlideBox, fill_color: str | None, *, border_color: str | None = None, border_width_pt: float = 0.0, rounded: bool = False):
        kind = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
        shape = slide.shapes.add_shape(kind, *self._box(box))
        if rounded:
            shape.adjustments[0] = 0.04
        if fill_color is not None:
            shape.fill.solid()
            shape.fill.fore_color.rgb = _color(fill_color)
        else:
            shape.fill.background()
        if border_color is not None and border_width_pt > 0:
            shape.line.color.rgb = _color(border_color)
            shape.line.width = Pt(border_width_pt)
        else:
            shape.line.fill.background()
        _clear_shape_shadow(shape)
        return shape

    def card(self, slide, box: SlideBox) -> None:
        prof = self.active_profile
        if not prof.has_cards:
            return
        self._rect(
            slide,
            box,
            prof.card_fill_color,
            border_color=prof.card_border_color,
            border_width_pt=prof.card_border_width_pt,
            rounded=True,
        )
        if prof.card_accent_bar:
            bar_h = min(0.012, box.height * 0.12)
            bar_box = SlideBox(x=box.x, y=box.y, width=box.width, height=bar_h)
            self._rect(slide, bar_box, prof.accent_color)

    def code(self, slide, region: Region):
        prof = self.active_profile
        code_cfg = prof.code
        style = prof.styles.code
        if region.placeholder is not None:
            shape = slide.placeholders[region.placeholder]
            geometry = self._box(region.box)
            if (shape.left, shape.top, shape.width, shape.height) != geometry:
                shape.left, shape.top, shape.width, shape.height = geometry
        else:
            shape = self._rect(
                slide,
                region.box,
                code_cfg.background_color,
                border_color=code_cfg.border_color,
                border_width_pt=code_cfg.border_width_pt,
                rounded=True,
            )
        frame = shape.text_frame
        frame.clear()
        self._format_frame(frame)
        frame.vertical_anchor = _ANCHORS[region.anchor]

        raw_lines = region.value.replace("\r\n", "\n").replace("\r", "\n").splitlines()
        if not raw_lines:
            raw_lines = [""]
        highlighted = highlight_lines(
            raw_lines,
            region.language,
            theme=code_cfg.syntax_theme,
            enabled=code_cfg.syntax_highlight,
        )
        font_name = style.font_name or "Courier New"
        base_color = _color(prof.color("code"))
        num_color_hex = LINE_NUMBER_COLORS.get(code_cfg.syntax_theme)
        num_color = _color(num_color_hex) if num_color_hex else base_color
        pad = len(str(len(raw_lines)))

        for idx, tokens in enumerate(highlighted):
            paragraph = frame.paragraphs[0] if idx == 0 else frame.add_paragraph()
            self._format_paragraph(paragraph, "code")
            if region.line_numbers:
                num_run = paragraph.add_run()
                num_run.text = f"{idx + 1:>{pad}}  "
                num_run.font.name = font_name
                num_run.font.size = Pt(style.font_size_pt)
                num_run.font.color.rgb = num_color
            for tok in tokens:
                run = paragraph.add_run()
                run.text = tok.text
                run.font.name = font_name
                run.font.size = Pt(style.font_size_pt)
                run.font.bold = tok.bold or style.bold
                run.font.italic = tok.italic or style.italic
                run.font.color.rgb = _color(tok.color) if tok.color else base_color
        return shape

    def formula(self, slide, region: Region):
        prof = self.active_profile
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
        style = prof.styles.formula
        font_name = style.font_name or prof.font_name
        color_hex = prof.color("formula")[1:]
        _append_omath_alt(
            paragraph,
            region.value,
            region.math or "unicode",
            font_name,
            color_hex,
            style.font_size_pt,
            bold=style.bold,
            italic=style.italic,
            display_para=True,
        )
        return shape

    def apply_chrome(self, slide, index: int, total: int, *, section_title: str | None = None) -> None:
        for region in chrome_regions(self.active_profile, index, total, section_title=section_title):
            if region.role == "logo" and region.image_path is not None:
                self.picture(slide, region.image_path, region.box)
            elif region.role in {"progress_bar", "progress_track"}:
                self._rect(slide, region.box, region.value)
            else:
                shape = slide.shapes.add_textbox(*self._box(region.box))
                self._write_text(shape.text_frame, region.content, region.role)
                shape.text_frame.vertical_anchor = _ANCHORS[region.anchor]

    def label(self, slide, region: Region):
        if region.role == "card":
            self.card(slide, region.box)
            return
        if region.role in {"rule", "progress_bar", "progress_track"}:
            self._rect(slide, region.box, region.value)
            return
        if region.role == "formula":
            self.formula(slide, region)
            return
        if region.role == "code":
            self.code(slide, region)
            return
        if region.placeholder is not None:
            shape = slide.placeholders[region.placeholder]
            geometry = self._box(region.box)
            if (shape.left, shape.top, shape.width, shape.height) != geometry:
                shape.left, shape.top, shape.width, shape.height = geometry
        else:
            shape = slide.shapes.add_textbox(*self._box(region.box))
        prefixes = region.item_prefixes(self.active_profile.bullet) if isinstance(region.content, tuple) else ()
        self._write_text(
            shape.text_frame,
            region.content,
            region.role,
            markup=region.markup,
            bullet_prefix=region.bullet_prefix,
            prefixes=prefixes,
            levels=region.list_levels,
        )
        shape.text_frame.vertical_anchor = _ANCHORS[region.anchor]

    def _items(
        self,
        slide,
        items: Iterable[ListItemInput],
        box: SlideBox,
        *,
        slot=False,
        markup: str | None = None,
        list_style: ListStyle = "bullet",
    ):
        shape = slide.shapes.add_textbox(*self._box(box)) if slot else self._frame(slide, box, "body")
        flat = flatten_list_items(list(items))
        texts = tuple(text for text, _ in flat)
        levels = tuple(lvl for _, lvl in flat)
        prefixes = list_item_prefixes(levels, list_style, self.active_profile.bullet)
        self._write_text(
            shape.text_frame,
            texts,
            "bullets",
            markup=markup,
            prefixes=prefixes,
            levels=levels,
        )
        return shape

    def add_title_slide(self, title, subtitle=None, author=None, lines=()):
        slide = self._blank()
        self._textbox(slide, title, self.active_profile.layout.cover_title, "cover_title")
        details = [value for value in (subtitle, author, *lines) if value]
        if details:
            self._textbox(slide, "\n".join(details), self.active_profile.layout.cover_details, "cover_details")
        return slide

    def add_contents_slide(self, title, items):
        return self.add_bullets_slide(title, items)

    def add_text_slide(self, title, text, subtitle=None, *, markup: str | None = None):
        slide = self._blank()
        self._title(slide, title)
        layout = self.active_profile.layout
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

    def add_bullets_slide(
        self, title, items, subtitle=None, *, markup: str | None = None, list_style: ListStyle = "bullet"
    ):
        slide = self._blank()
        self._title(slide, title)
        layout = self.active_profile.layout
        if subtitle:
            self._textbox(slide, subtitle, layout.subtitle, "subtitle")
        self._items(
            slide,
            items,
            layout.content_with_subtitle if subtitle else layout.content,
            markup=markup,
            list_style=list_style,
        )
        return slide

    def add_two_column_slide(
        self,
        title,
        left,
        right,
        left_title=None,
        right_title=None,
        *,
        markup: str | None = None,
        list_style: ListStyle = "bullet",
    ):
        slide = self._blank()
        self._title(slide, title)
        layout = self.active_profile.layout
        columns = layout.columns(bool(left_title or right_title))
        for name, items, heading in (("left", left, left_title), ("right", right, right_title)):
            box = columns[name]
            if heading:
                title_box = SlideBox(
                    x=box.x, y=layout.content.y, width=box.width, height=layout.column_title_height
                )
                self._textbox(slide, heading, title_box, "column_title")
            self._items(slide, items, box, slot=True, markup=markup, list_style=list_style)
        return slide

    def add_table_slide(self, title, table_resource: TableResource, *, options=None):
        slide = self._blank()
        self._title(slide, title)
        self.table(slide, table_resource, self.active_profile.layout.content, options=options)
        return slide

    def table(self, slide, table_resource: TableResource, box: SlideBox, *, options=None):
        prof = self.active_profile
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

        eff_markup = options.effective_markup(table_resource) if options is not None else table_resource.markup
        eff_math = options.effective_math(table_resource) if options is not None else table_resource.math
        alignments = options.column_alignments if options is not None else None
        zebra_color = options.zebra_fill_color if options is not None else None
        highlight_rows = set(options.highlight_rows) if options is not None else set()
        highlight_cols = set(options.highlight_columns) if options is not None else set()
        highlight_fill = prof.highlight_fill_color()

        for row_index, row in enumerate(values):
            header = row_index == 0 and has_header
            body_idx = row_index - int(has_header)
            for column_index, value in enumerate(row):
                cell = shape.table.cell(row_index, column_index)
                if cell.is_spanned:
                    continue
                if header:
                    fill_hex = prof.table_header_fill_color
                elif body_idx in highlight_rows or column_index in highlight_cols:
                    fill_hex = highlight_fill
                elif zebra_color and body_idx % 2 == 1:
                    fill_hex = zebra_color
                else:
                    fill_hex = prof.table_cell_fill_color
                cell.fill.solid()
                cell.fill.fore_color.rgb = _color(fill_hex)
                for side in ("left", "right", "top", "bottom"):
                    setattr(cell, f"margin_{side}", Inches(prof.text_margin_inches))
                col_align = alignments[column_index] if alignments is not None else None
                role = "table_header" if header else "table_cell"
                self._write_text(
                    cell.text_frame,
                    str(value),
                    role,
                    markup=eff_markup,
                    math=eff_math,
                    alignment=col_align,
                )
        return shape

    def add_composition_slide(self, title):
        slide = self._blank()
        if title:
            self._title(slide, title)
        return slide

    def add_figure_slide(self, title, image_path: Path, caption=None, *, svg_bytes: bytes | None = None):
        slide = self.add_composition_slide(title)
        self.picture(slide, image_path, self.active_profile.layout.content, svg_bytes=svg_bytes)
        if caption:
            self._textbox(slide, caption, self.active_profile.layout.caption, "caption")
        return slide

    def add_chart_slide(self, title, resource, caption=None):
        slide = self.add_composition_slide(title)
        self.chart(slide, resource, self.active_profile.layout.content)
        if caption:
            self._textbox(slide, caption, self.active_profile.layout.caption, "caption")
        return slide

    def chart(self, slide, resource, box: SlideBox):
        return add_chart(slide, self._box(box), resource)

    @staticmethod
    def _attach_svg_blip(slide, shape, svg_bytes: bytes) -> None:
        blip = shape._element.find(f".//{qn('a:blip')}")
        if blip is None:
            return
        part = slide.part
        package = part.package
        svg_part = Part(package.next_partname("/ppt/media/svg%d.svg"), SVG_CONTENT_TYPE, package, svg_bytes)
        r_id = part.relate_to(svg_part, RT.IMAGE)
        ext_lst = blip.find(qn("a:extLst"))
        if ext_lst is None:
            ext_lst = etree.SubElement(blip, qn("a:extLst"))
        ext = etree.SubElement(ext_lst, qn("a:ext"), uri=ASVG_URI)
        svg_blip = etree.SubElement(ext, f"{{{ASVG_NS}}}svgBlip", nsmap={"asvg": ASVG_NS})
        svg_blip.set(qn("r:embed"), r_id)

    def picture(self, slide, image_path: Path, box: SlideBox, *, svg_bytes: bytes | None = None):
        if svg_bytes is None and image_path.suffix.lower() == ".svg":
            clean_svg = validate_svg(image_path)
            with TemporaryDirectory(prefix="docgen-svg-") as tmp:
                png_path = rasterize_svg_to_png(clean_svg, Path(tmp) / "fallback.png")
                return self.picture(slide, png_path, box, svg_bytes=clean_svg)
        image_width, image_height = Image.from_file(str(image_path)).size
        left, top, box_width, box_height = self._box(box)
        scale = min(box_width / image_width, box_height / image_height)
        width, height = round(image_width * scale), round(image_height * scale)
        shape = slide.shapes.add_picture(
            str(image_path),
            left + (box_width - width) // 2,
            top + (box_height - height) // 2,
            width=width,
            height=height,
        )
        if svg_bytes is not None:
            self._attach_svg_blip(slide, shape, svg_bytes)
        return shape

    def add_sources_slide(self, title, items):
        return self.add_bullets_slide(title, items)

    def add_thanks_slide(self, title, subtitle=None):
        slide = self._blank()
        self._textbox(slide, title, self.active_profile.layout.closing_title, "closing_title")
        if subtitle:
            self._textbox(slide, subtitle, self.active_profile.layout.closing_subtitle, "closing_subtitle")
        return slide
