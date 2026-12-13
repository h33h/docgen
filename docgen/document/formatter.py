"""Apply a DOCX style profile to page settings and semantic Word styles."""

from docx.enum.section import WD_ORIENT
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from docgen.config.common import Alignment
from docgen.config.document import SectionPage
from docgen.config.document_style import (
    DocumentPageStyle,
    DocumentStyleProfile,
    DocumentTextStyle,
)

STYLE_NAMES = {
    "body": "Normal",
    "list": "Docgen List",
    "table_cell": "Docgen Table Cell",
    "table_header": "Docgen Table Header",
    "table_caption": "Docgen Table Caption",
    "figure_caption": "Docgen Figure Caption",
    "listing_caption": "Docgen Listing Caption",
    "code": "Docgen Code Block",
    "bibliography": "Docgen Bibliography",
    "glossary": "Docgen Glossary",
    "page_number": "Docgen Page Number",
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

    def apply(self, doc, first_page: SectionPage | None = None, *, preserve: bool = False) -> None:
        for (code, link), name in INLINE_STYLES.items():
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
        for role, name in STYLE_NAMES.items():
            if not preserve or name not in doc.styles:
                self.apply_text_style(doc, name, getattr(self.profile.styles, role))
        for level in range(1, 7):
            config = getattr(self.profile.styles, f"heading_{level}")
            for listed in (True, False):
                name = heading_style_name(level, listed)
                if preserve and name in doc.styles:
                    continue
                style = self.apply_text_style(doc, name, config)
                properties = style.element.get_or_add_pPr()
                outline = properties.find(qn("w:outlineLvl"))
                if outline is None:
                    outline = OxmlElement("w:outlineLvl")
                    properties.append(outline)
                outline.set(qn("w:val"), str(level - 1 if listed else 9))
        if not preserve or first_page is not None:
            self._apply_page(doc.sections[-1], first_page, first=True)

    def start_section(self, doc, page: SectionPage) -> None:
        self._apply_page(doc.add_section(), page, first=False)

    def _apply_page(self, section, overrides: SectionPage | None, *, first: bool) -> None:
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
        config = self.profile.page_number
        if config.position == "off":
            return
        show = overrides.show_number if overrides else True
        explicit_show = overrides is not None and "show_number" in overrides.model_fields_set
        section.different_first_page_header_footer = first and not explicit_show and not config.show_on_first_page
        start = overrides.start if overrides else None
        self._set_start(section, start or (config.start if first else None))
        container = section.header if config.position == "header" else section.footer
        # Word otherwise links the new section to its predecessor and alters both.
        container.is_linked_to_previous = False
        if show:
            self._add_page_field(container)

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
        paragraph.line_spacing = config.line_spacing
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

    @staticmethod
    def _add_page_field(container) -> None:
        first_para = container.paragraphs[0]
        if first_para.text or first_para._p.xpath(".//w:fldChar | .//w:drawing"):
            paragraph = container.add_paragraph()
        else:
            paragraph = first_para
        paragraph.style = STYLE_NAMES["page_number"]
        run = paragraph.add_run()
        begin = OxmlElement("w:fldChar")
        begin.set(qn("w:fldCharType"), "begin")
        instruction = OxmlElement("w:instrText")
        instruction.set(qn("xml:space"), "preserve")
        instruction.text = " PAGE "
        end = OxmlElement("w:fldChar")
        end.set(qn("w:fldCharType"), "end")
        run._r.extend((begin, instruction, end))
