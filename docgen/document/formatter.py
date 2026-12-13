"""Apply a DOCX style profile to page settings and semantic Word styles."""

import re
from pathlib import Path

from docx.enum.section import WD_ORIENT
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Emu, Pt, RGBColor

from docgen.config.common import Alignment
from docgen.config.document import SectionPage
from docgen.config.document_style import (
    DocumentPageStyle,
    DocumentStyleProfile,
    DocumentTextStyle,
    HeaderFooterZones,
)
from docgen.document.fields import begin_field, enable_updates, field_mark

_BAND_FIELD = re.compile(r"(\{\{field:(?:page|page_count|pages)\}\})")

STYLE_NAMES = {
    "body": "Normal",
    "list": "Docgen List",
    "table_cell": "Docgen Table Cell",
    "table_header": "Docgen Table Header",
    "table_caption": "Docgen Table Caption",
    "figure": "Docgen Figure",
    "figure_caption": "Docgen Figure Caption",
    "listing_caption": "Docgen Listing Caption",
    "code": "Docgen Code Block",
    "bibliography": "Docgen Bibliography",
    "glossary": "Docgen Glossary",
    "page_number": "Docgen Page Number",
    "header": "Docgen Header",
    "footer": "Docgen Footer",
    "blockquote": "Docgen Blockquote",
    "blockquote_attribution": "Docgen Blockquote Attribution",
    "callout": "Docgen Callout",
    "callout_title": "Docgen Callout Title",
    "appendix_label": "Docgen Appendix Label",
    "toc_entry": "Docgen Contents",
    "formula": "Docgen Formula",
    "formula_explanation": "Docgen Formula Explanation",
    "form": "Docgen Form",
    "note": "Docgen Note",
    "footnote": "Docgen Footnote",
}
_ALIGNMENTS = {
    Alignment.LEFT: WD_ALIGN_PARAGRAPH.LEFT,
    Alignment.CENTER: WD_ALIGN_PARAGRAPH.CENTER,
    Alignment.RIGHT: WD_ALIGN_PARAGRAPH.RIGHT,
    Alignment.JUSTIFY: WD_ALIGN_PARAGRAPH.JUSTIFY,
}
INLINE_STYLES = {
    (True, False): "Docgen Code",
    (False, True): "Docgen Link",
    (True, True): "Docgen Linked Code",
}


def paragraph_alignment(alignment: Alignment):
    return _ALIGNMENTS[alignment]


def heading_style_name(level: int, include_in_toc: bool = True) -> str:
    return f"Heading {level}" if include_in_toc else f"Docgen Unlisted Heading {level}"


class DocumentFormatter:
    def __init__(self, profile: DocumentStyleProfile):
        if not isinstance(profile, DocumentStyleProfile):
            raise ValueError("DOCX style profile must be resolved by load_project")
        self.profile = profile

    def apply(
        self,
        doc,
        first_page: SectionPage | None = None,
        *,
        preserve: bool = False,
        odd_even: bool | None = None,
    ) -> None:
        for (code, link) in INLINE_STYLES:
            name = self.profile.inline_style_name(code, link)
            if preserve and name in doc.styles:
                continue
            style = (
                doc.styles[name]
                if name in doc.styles
                else doc.styles.add_style(name, WD_STYLE_TYPE.CHARACTER)
            )
            if code:
                style.font.name = self.profile.inline.code_font_name
            if link:
                style.font.color.rgb = RGBColor.from_string(self.profile.inline.link_color[1:])
                style.font.underline = self.profile.inline.link_underline
        for role in STYLE_NAMES:
            name = self.profile.style_name(role)
            if not preserve or name not in doc.styles:
                cfg = getattr(self.profile.styles, role)
                if role == "figure" and cfg.alignment is None:
                    cfg = cfg.model_copy(update={"alignment": self.profile.figures.alignment})
                self.apply_text_style(doc, name, cfg)
        for level in range(1, 7):
            config = getattr(self.profile.styles, f"heading_{level}")
            for listed in (True, False):
                name = self.profile.heading_style_name(level, listed)
                if preserve and name in doc.styles:
                    continue
                style = self.apply_text_style(doc, name, config)
                properties = style.element.get_or_add_pPr()
                outline = properties.find(qn("w:outlineLvl"))
                if outline is None:
                    outline = OxmlElement("w:outlineLvl")
                    properties.append(outline)
                outline.set(qn("w:val"), str(level - 1 if listed else 9))
        if odd_even is None:
            odd_even = self.profile.header.different_odd_even or self.profile.footer.different_odd_even
        if odd_even:
            doc.settings.odd_and_even_pages_header_footer = True
        if not preserve or first_page is not None:
            self._apply_page(doc, doc.sections[-1], first_page, first=True)

    def start_section(self, doc, page: SectionPage) -> None:
        self._apply_page(doc, doc.add_section(), page, first=False)

    def _apply_page(self, doc, section, overrides: SectionPage | None, *, first: bool) -> None:
        page = overrides.layout(self.profile.page) if overrides else self.profile.page
        self._set_dimensions(section, page)
        properties = section._sectPr
        existing = properties.find(qn("w:vAlign"))
        if existing is not None:
            properties.remove(existing)
        if overrides and overrides.vertical_alignment != "top":
            align = OxmlElement("w:vAlign")
            align.set(qn("w:val"), overrides.vertical_alignment)
            properties.insert_element_before(align, "w:noEndnote", "w:titlePg", "w:docGrid")

        header_cfg = (
            overrides.resolve_header(self.profile, first_section=first)
            if overrides
            else (self.profile.header if first else self.profile.header.model_copy(update={"first": None}))
        )
        footer_cfg = (
            overrides.resolve_footer(self.profile, first_section=first)
            if overrides
            else (self.profile.footer if first else self.profile.footer.model_copy(update={"first": None}))
        )
        header_disabled = bool(overrides and overrides.header and overrides.header.enabled is False)
        footer_disabled = bool(overrides and overrides.footer and overrides.footer.enabled is False)

        if header_cfg.different_odd_even or footer_cfg.different_odd_even:
            doc.settings.odd_and_even_pages_header_footer = True
        odd_even = bool(doc.settings.odd_and_even_pages_header_footer)

        config = self.profile.page_number
        pn_on = config.position != "off"
        show = overrides.show_number if overrides else True
        explicit_show = overrides is not None and "show_number" in overrides.model_fields_set
        start = overrides.start if overrides else None

        if pn_on:
            self._set_start(section, start or (config.start if first else None))
        elif start is not None or (
            first and config.start != 1 and (header_cfg.has_page_field or footer_cfg.has_page_field)
        ):
            self._set_start(section, start or config.start)

        if first and not pn_on and not header_cfg.is_active and not footer_cfg.is_active and not header_disabled and not footer_disabled:
            return

        explicit_hdr_first = bool(
            overrides and overrides.header and "show_on_first_page" in overrides.header.model_fields_set
        )
        explicit_ftr_first = bool(
            overrides and overrides.footer and "show_on_first_page" in overrides.footer.model_fields_set
        )
        if header_cfg.has_primary_or_even:
            header_hide_first = (first or explicit_hdr_first) and not header_cfg.show_on_first_page
        elif config.position == "header":
            header_hide_first = first and not explicit_show and not config.show_on_first_page
        else:
            header_hide_first = False

        if footer_cfg.has_primary_or_even:
            footer_hide_first = (first or explicit_ftr_first) and not footer_cfg.show_on_first_page
        elif config.position == "footer":
            footer_hide_first = first and not explicit_show and not config.show_on_first_page
        else:
            footer_hide_first = False

        diff_first = header_hide_first or footer_hide_first or header_cfg.has_first or footer_cfg.has_first
        section.different_first_page_header_footer = diff_first

        self._apply_band(
            doc,
            section,
            kind="header",
            cfg=header_cfg,
            disabled=header_disabled or (not first and not header_cfg.is_active and config.position != "header"),
            use_page_number=config.position == "header",
            show_page_number=show,
            diff_first=diff_first,
            hide_first=header_hide_first,
            odd_even=odd_even,
        )
        self._apply_band(
            doc,
            section,
            kind="footer",
            cfg=footer_cfg,
            disabled=footer_disabled or (not first and not footer_cfg.is_active and config.position != "footer"),
            use_page_number=config.position == "footer",
            show_page_number=show,
            diff_first=diff_first,
            hide_first=footer_hide_first,
            odd_even=odd_even,
        )

    def _apply_band(
        self,
        doc,
        section,
        *,
        kind: str,
        cfg,
        disabled: bool,
        use_page_number: bool,
        show_page_number: bool,
        diff_first: bool,
        hide_first: bool,
        odd_even: bool,
    ) -> None:
        primary = section.header if kind == "header" else section.footer
        first_container = section.first_page_header if kind == "header" else section.first_page_footer
        even_container = section.even_page_header if kind == "header" else section.even_page_footer

        if cfg.has_primary_or_even:
            primary.is_linked_to_previous = False
            self._render_band(
                doc,
                section,
                primary,
                cfg,
                kind=kind,
                border_color=cfg.border_color,
                border_width_pt=cfg.border_width_pt,
            )
            if odd_even:
                even_container.is_linked_to_previous = False
                even_zones = cfg.even_zones() if cfg.different_odd_even else cfg
                self._render_band(
                    doc,
                    section,
                    even_container,
                    even_zones,
                    kind=kind,
                    border_color=cfg.border_color,
                    border_width_pt=cfg.border_width_pt,
                )
        elif disabled:
            primary.is_linked_to_previous = False
            self._clear_container(primary)
            if odd_even:
                even_container.is_linked_to_previous = False
                self._clear_container(even_container)
        elif use_page_number:
            # Word otherwise links the new section to its predecessor and alters both.
            primary.is_linked_to_previous = False
            if show_page_number:
                self._add_page_field(primary)
                if odd_even:
                    even_container.is_linked_to_previous = False
                    self._add_page_field(even_container)
            else:
                self._clear_container(primary)
                if odd_even:
                    even_container.is_linked_to_previous = False
                    self._clear_container(even_container)
        elif cfg.has_first:
            primary.is_linked_to_previous = False
            self._clear_container(primary)
            if odd_even:
                even_container.is_linked_to_previous = False
                self._clear_container(even_container)

        if diff_first:
            first_container.is_linked_to_previous = False
            if cfg.has_first:
                self._render_band(
                    doc,
                    section,
                    first_container,
                    cfg.first,
                    kind=kind,
                    border_color=cfg.border_color,
                    border_width_pt=cfg.border_width_pt,
                )
            elif hide_first or disabled:
                self._clear_container(first_container)
            elif cfg.has_primary_or_even:
                self._render_band(
                    doc,
                    section,
                    first_container,
                    cfg,
                    kind=kind,
                    border_color=cfg.border_color,
                    border_width_pt=cfg.border_width_pt,
                )
            elif use_page_number:
                if show_page_number:
                    self._add_page_field(first_container)
                else:
                    self._clear_container(first_container)

    @staticmethod
    def _clear_container(container) -> None:
        for table in list(container.tables):
            table._element.getparent().remove(table._element)
        paragraphs = list(container.paragraphs)
        for extra in paragraphs[1:]:
            extra._element.getparent().remove(extra._element)
        if paragraphs:
            p = paragraphs[0]
            p.clear()
            p_pr = p._p.find(qn("w:pPr"))
            if p_pr is not None:
                for tag in ("w:pBdr", "w:shd", "w:tabs"):
                    stale = p_pr.find(qn(tag))
                    if stale is not None:
                        p_pr.remove(stale)

    def _band_style_name(self, doc, kind: str, override: DocumentTextStyle | None) -> str:
        base_name = self.profile.style_name(kind)
        if override is None:
            return base_name
        patch = override.model_dump(exclude_none=True)
        if not patch:
            return base_name
        base_cfg = getattr(self.profile.styles, kind)
        if override.line_spacing_pt is not None:
            patch["line_spacing"] = None
            patch["line_spacing_rule"] = override.line_spacing_rule or "exact"
        elif override.line_spacing is not None:
            patch["line_spacing_pt"] = None
            patch["line_spacing_rule"] = None
        merged = base_cfg.model_copy(update=patch)
        name = f"{base_name} {len(doc.styles)}"
        self.apply_text_style(doc, name, merged)
        return name

    def _render_band(
        self,
        doc,
        section,
        container,
        zones: HeaderFooterZones,
        *,
        kind: str,
        border_color: str | None = None,
        border_width_pt: float | None = None,
    ) -> None:
        self._clear_container(container)
        style_name = self._band_style_name(doc, kind, zones.style)
        content_width = section.page_width - section.left_margin - section.right_margin

        def split_lines(value: str | None) -> list[str]:
            if not value:
                return []
            return value.replace("\r\n", "\n").replace("\r", "\n").split("\n")

        zone_lines = {name: split_lines(getattr(zones, name)) for name in ("left", "center", "right")}
        active_zones = [
            name
            for name in ("left", "center", "right")
            if zone_lines[name] or (zones.logo is not None and zones.logo.position == name)
        ]
        single_zone = active_zones[0] if len(active_zones) == 1 else None
        line_count = max(1, *(len(lines) for lines in zone_lines.values()))

        resolved_band = self.profile.styles.resolved(kind)
        if zones.style is not None:
            patch = zones.style.model_dump(exclude_none=True)
            if zones.style.line_spacing_pt is not None:
                patch["line_spacing"] = None
                patch["line_spacing_rule"] = zones.style.line_spacing_rule or "exact"
            elif zones.style.line_spacing is not None:
                patch["line_spacing_pt"] = None
                patch["line_spacing_rule"] = None
            resolved_band = resolved_band.model_copy(update=patch)
        has_exact_spacing = (
            resolved_band.line_spacing_pt is not None and resolved_band.line_spacing_rule == "exact"
        )

        def write_zone(paragraph, name: str, text: str, *, include_logo: bool) -> None:
            if include_logo and zones.logo is not None and zones.logo.position == name:
                run = paragraph.add_run()
                kwargs = {}
                if zones.logo.width_cm is not None:
                    kwargs["width"] = Cm(zones.logo.width_cm)
                if zones.logo.height_cm is not None:
                    kwargs["height"] = Cm(zones.logo.height_cm)
                if not kwargs:
                    kwargs["height"] = Cm(0.8)
                if zones.logo.path.suffix.lower() == ".svg":
                    from tempfile import TemporaryDirectory

                    from docgen.config.svg import rasterize_svg_to_png, validate_svg
                    from docgen.document.blocks.figure import attach_svg_blip

                    clean_svg = validate_svg(zones.logo.path)
                    with TemporaryDirectory(prefix="docgen-svg-") as tmp:
                        png_path = rasterize_svg_to_png(clean_svg, Path(tmp) / "logo.png")
                        run.add_picture(str(png_path), **kwargs)
                    attach_svg_blip(run, clean_svg)
                else:
                    run.add_picture(str(zones.logo.path), **kwargs)
                if text:
                    paragraph.add_run(" ")
            if text:
                self._add_band_text(doc, paragraph, text)

        paragraphs = []
        for idx in range(line_count):
            paragraph = container.paragraphs[0] if idx == 0 else container.add_paragraph()
            paragraph.style = style_name
            paragraphs.append(paragraph)
            if idx == 0 and zones.logo is not None and has_exact_spacing:
                paragraph.paragraph_format.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
                paragraph.paragraph_format.line_spacing = 1.0

            left_text = zone_lines["left"][idx] if idx < len(zone_lines["left"]) else ""
            center_text = zone_lines["center"][idx] if idx < len(zone_lines["center"]) else ""
            right_text = zone_lines["right"][idx] if idx < len(zone_lines["right"]) else ""

            if single_zone is not None:
                paragraph.alignment = {
                    "left": WD_ALIGN_PARAGRAPH.LEFT,
                    "center": WD_ALIGN_PARAGRAPH.CENTER,
                    "right": WD_ALIGN_PARAGRAPH.RIGHT,
                }[single_zone]
                text = {"left": left_text, "center": center_text, "right": right_text}[single_zone]
                write_zone(paragraph, single_zone, text, include_logo=(idx == 0))
            else:
                paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
                tabs = paragraph.paragraph_format.tab_stops
                tabs.add_tab_stop(Emu(content_width // 2), WD_TAB_ALIGNMENT.CENTER)
                tabs.add_tab_stop(Emu(content_width), WD_TAB_ALIGNMENT.RIGHT)
                has_center = bool(center_text) or (idx == 0 and zones.logo is not None and zones.logo.position == "center")
                has_right = bool(right_text) or (idx == 0 and zones.logo is not None and zones.logo.position == "right")
                write_zone(paragraph, "left", left_text, include_logo=(idx == 0))
                if has_center or has_right:
                    paragraph.add_run("\t")
                    write_zone(paragraph, "center", center_text, include_logo=(idx == 0))
                if has_right:
                    paragraph.add_run("\t")
                    write_zone(paragraph, "right", right_text, include_logo=(idx == 0))

        if border_color is not None and paragraphs:
            target_para = paragraphs[-1] if kind == "header" else paragraphs[0]
            p_pr = target_para._p.get_or_add_pPr()
            existing = p_pr.find(qn("w:pBdr"))
            if existing is not None:
                p_pr.remove(existing)
            p_bdr = OxmlElement("w:pBdr")
            side = OxmlElement("w:bottom" if kind == "header" else "w:top")
            side.set(qn("w:val"), "single")
            side.set(qn("w:sz"), str(max(1, round((border_width_pt or 0.5) * 8))))
            side.set(qn("w:space"), "4")
            side.set(qn("w:color"), border_color[1:])
            p_bdr.append(side)
            p_pr.insert_element_before(p_bdr, "w:shd", "w:tabs", "w:spacing", "w:ind", "w:jc")

    @staticmethod
    def _add_band_text(doc, paragraph, text: str) -> None:
        for part in _BAND_FIELD.split(text):
            if not part:
                continue
            if part == "{{field:page}}":
                begin_field(paragraph.add_run(), " PAGE ")
                paragraph.add_run()._r.append(field_mark("end"))
            elif part in ("{{field:page_count}}", "{{field:pages}}"):
                enable_updates(doc)
                begin_field(paragraph.add_run(), " NUMPAGES ")
                paragraph.add_run()._r.append(field_mark("end"))
            else:
                paragraph.add_run(part)

    @staticmethod
    def _set_dimensions(section, page: DocumentPageStyle) -> None:
        width, height = page.dimensions_cm
        section.orientation = WD_ORIENT.LANDSCAPE if page.orientation == "landscape" else WD_ORIENT.PORTRAIT
        section.page_width, section.page_height = Cm(width), Cm(height)
        for side in ("left", "right", "top", "bottom"):
            setattr(section, f"{side}_margin", Cm(getattr(page.margins, f"{side}_cm")))
        section.header_distance = Cm(page.header_distance_cm)
        section.footer_distance = Cm(page.footer_distance_cm)

    @staticmethod
    def _set_start(section, start: int | None) -> None:
        numbering = section._sectPr.find(qn("w:pgNumType"))
        if numbering is not None:
            section._sectPr.remove(numbering)
        if start is not None:
            numbering = OxmlElement("w:pgNumType")
            numbering.set(qn("w:start"), str(start))
            section._sectPr.insert_element_before(numbering, "w:cols", "w:vAlign", "w:titlePg", "w:docGrid")

    @staticmethod
    def apply_text_style(doc, name: str, config: DocumentTextStyle):
        style = (
            doc.styles[name] if name in doc.styles else doc.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
        )
        if name != "Normal":
            style.base_style = doc.styles["Normal"]
        properties = style.element.get_or_add_rPr()
        fonts = properties.find(qn("w:rFonts"))
        if fonts is not None:
            properties.remove(fonts)
        for cs_tag in ("w:bCs", "w:iCs", "w:szCs"):
            stale = properties.find(qn(cs_tag))
            if stale is not None:
                properties.remove(stale)
        style.font.name = config.font_name
        if config.font_name is not None:
            properties.get_or_add_rFonts().set(qn("w:eastAsia"), config.font_name)
        style.font.size = Pt(config.font_size_pt) if config.font_size_pt is not None else None
        style.font.bold, style.font.italic = config.bold, config.italic
        style.font.all_caps = config.all_caps
        style.font.color.rgb = RGBColor.from_string(config.color[1:]) if config.color else None
        paragraph = style.paragraph_format
        paragraph.alignment = paragraph_alignment(config.alignment) if config.alignment is not None else None
        if config.line_spacing_pt is not None:
            paragraph.line_spacing_rule = (
                WD_LINE_SPACING.AT_LEAST
                if config.line_spacing_rule == "at_least"
                else WD_LINE_SPACING.EXACTLY
            )
            paragraph.line_spacing = Pt(config.line_spacing_pt)
        elif config.line_spacing is not None:
            paragraph.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
            paragraph.line_spacing = config.line_spacing
        else:
            paragraph.line_spacing = None
            paragraph.line_spacing_rule = None
        paragraph.first_line_indent = (
            Cm(config.first_line_indent_cm) if config.first_line_indent_cm is not None else None
        )
        for key in ("space_before", "space_after"):
            value = getattr(config, f"{key}_pt")
            setattr(paragraph, key, Pt(value) if value is not None else None)
        for key in ("keep_with_next", "keep_together", "widow_control", "page_break_before"):
            setattr(paragraph, key, getattr(config, key))
        p_pr = style.element.get_or_add_pPr()
        existing = p_pr.find(qn("w:suppressAutoHyphens"))
        if existing is not None:
            p_pr.remove(existing)
        if config.suppress_hyphenation is not None:
            suppress = OxmlElement("w:suppressAutoHyphens")
            suppress.set(qn("w:val"), str(int(config.suppress_hyphenation)))
            p_pr.insert_element_before(suppress, "w:spacing", "w:ind", "w:jc", "w:outlineLvl")
        return style

    def _add_page_field(self, container) -> None:
        first_para = container.paragraphs[0]
        if first_para.text or first_para._p.xpath(".//w:fldChar | .//w:drawing"):
            paragraph = container.add_paragraph()
        else:
            paragraph = first_para
        paragraph.style = self.profile.style_name("page_number")
        run = paragraph.add_run()
        begin = OxmlElement("w:fldChar")
        begin.set(qn("w:fldCharType"), "begin")
        instruction = OxmlElement("w:instrText")
        instruction.set(qn("xml:space"), "preserve")
        instruction.text = " PAGE "
        end = OxmlElement("w:fldChar")
        end.set(qn("w:fldCharType"), "end")
        run._r.extend((begin, instruction, end))
