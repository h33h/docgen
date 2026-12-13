"""Pydantic contract for generic DOCX projects."""

from __future__ import annotations

from bisect import bisect_right
from pathlib import Path
from string import Formatter
from typing import Annotated, Literal

from pydantic import Field, PositiveInt, model_validator

from docgen.components import extend

from .bibliography import BibliographyStyle, Reference
from .bibliography import ReferenceConfig as ReferenceConfig
from .common import Alignment, StrictModel
from .data import Key
from .document_style import (
    DocumentHeaderFooter,
    DocumentPageStyle,
    DocumentStyleProfile,
    DocumentTextStyle,
    HeaderFooterLogo,
    HeaderFooterZones,
    PageSize,
    validate_header_footer_text,
)
from .math import MathFormat, latex_xml, paragraph_chunks, validate_inline_syntax
from .native_charts import NATIVE_CHARTS
from .project import ProjectBase
from .resources import BarFigure as BarFigure
from .resources import CategoryFigure as CategoryFigure
from .resources import ChartOptions as ChartOptions
from .resources import FigureResource as FigureResource
from .resources import HorizontalBarFigure as HorizontalBarFigure
from .resources import ImageFigure as ImageFigure
from .resources import PieFigure as PieFigure
from .resources import PieOptions as PieOptions
from .resources import ResourcesConfig
from .resources import StructureConnection as StructureConnection
from .resources import StructureFigure as StructureFigure
from .resources import StructureNode as StructureNode
from .resources import StructureOptions as StructureOptions
from .resources import TableResource as TableResource
from .style_common import HexColor, NonNegativeNumber, PositiveNumber


class DocumentMetadata(StrictModel):
    title: Annotated[str, Field(max_length=255)] | None = None
    author: Annotated[str, Field(max_length=255)] | None = None
    subject: Annotated[str, Field(max_length=255)] | None = None
    keywords: Annotated[str, Field(max_length=255)] | None = None
    comments: Annotated[str, Field(max_length=255)] | None = None
    category: Annotated[str, Field(max_length=255)] | None = None


class DocumentNode(StrictModel):
    id: str | None = Field(default=None, pattern=r"^[\w.-]+$")
    role: str | None = Field(default=None, min_length=1)
    tags: list[Key] = Field(default_factory=list)


class MarkedBlock(DocumentNode):
    markup: Literal["markdown"] | None = None

    @model_validator(mode="after")
    def checked_markup(self):
        if isinstance(self, ParagraphBlock):
            if self.markup:
                from docgen.project.markdown import inline_spans, paragraph_inline_chunks

                if self.math:
                    list(paragraph_inline_chunks(self.text, self.markup, self.math))
                else:
                    inline_spans(self.text, self.markup)
            return self
        if isinstance(self, (BlockquoteBlock, CalloutBlock)):
            return self
        values = self.items if hasattr(self, "items") else [self.text]
        for value in values:
            validate_inline_syntax(value, self.markup, None)
        return self


class ParagraphBlock(MarkedBlock):
    type: Literal["paragraph"]
    math: MathFormat | None = None
    text: str
    alignment: Alignment | None = None
    bold: bool | None = None
    italic: bool | None = None
    space_before_pt: NonNegativeNumber | None = None
    space_after_pt: NonNegativeNumber | None = None

    @model_validator(mode="after")
    def inline_syntax(self):
        for kind, value in paragraph_chunks(self.text, self.math):
            if kind == "math" and "{{footnote:" in value:
                raise ValueError("footnotes must be outside inline math")
            if kind == "math" and self.math == "latex":
                latex_xml(value)
        return self


class HeadingBlock(MarkedBlock):
    type: Literal["heading"]
    text: str
    level: int = Field(ge=1, le=6)
    alignment: Alignment | None = None
    include_in_toc: bool = True
    numbered: bool | None = None


class BulletListBlock(MarkedBlock):
    type: Literal["bullet_list"]
    items: list[str] = Field(min_length=1)
    level: int = Field(default=0, ge=0, le=8)


class NumberedListBlock(MarkedBlock):
    type: Literal["numbered_list"]
    items: list[str] = Field(min_length=1)
    level: int = Field(default=0, ge=0, le=8)
    start: PositiveInt = 1
    format: Literal["decimal", "letter"] | None = None


class TableBlock(DocumentNode):
    type: Literal["table"]
    ref: str
    caption: str | None = None
    note: str | None = None
    markup: Literal["markdown"] | None = None
    math: MathFormat | None = None
    number_columns: bool = False
    repeat_column_numbers: bool = False
    rows_per_page: PositiveInt | None = None
    break_before_rows: list[PositiveInt] = Field(default_factory=list)
    column_alignments: list[Alignment] | None = None

    def effective_markup(self, table: TableResource) -> Literal["markdown"] | None:
        return self.markup if self.markup is not None else table.markup

    def effective_math(self, table: TableResource) -> MathFormat | None:
        return self.math if self.math is not None else table.math

    @model_validator(mode="after")
    def split_options(self):
        if self.repeat_column_numbers and not self.number_columns:
            raise ValueError("repeat_column_numbers requires number_columns")
        if self.rows_per_page and self.break_before_rows:
            raise ValueError("cannot combine rows_per_page and break_before_rows")
        if self.break_before_rows != sorted(set(self.break_before_rows)):
            raise ValueError("break_before_rows must be strictly increasing")
        return self

    def breaks(self, row_count: int):
        if self.rows_per_page:
            return range(self.rows_per_page, row_count, self.rows_per_page)
        return self.break_before_rows

    def validate_for(self, table: TableResource):
        if self.column_alignments is not None and len(self.column_alignments) != len(table.rows[0]):
            raise ValueError(f"{self.ref}: column_alignments must match table width")
        breaks = self.breaks(len(table.rows))
        if breaks and breaks[-1] >= len(table.rows):
            raise ValueError(f"{self.ref}: break_before_rows outside table")
        for merge in table.merges:
            first = merge.row - int(table.headers is not None)
            part = bisect_right(breaks, first)
            if part < len(breaks) and breaks[part] < first + merge.row_span:
                raise ValueError(f"{self.ref}: merged cells cannot cross table breaks")
        markup = self.effective_markup(table)
        math = self.effective_math(table)
        cells = [*(table.headers or []), *(cell for row in table.rows for cell in row)]
        if self.note:
            cells.append(self.note)
        for cell in cells:
            validate_inline_syntax(cell, markup, math)


class FigureBlock(DocumentNode):
    type: Literal["figure"]
    native: bool = False
    vector: bool = False
    ref: str
    caption: str | None = None
    note: str | None = None
    width_inches: PositiveNumber | None = None

    @model_validator(mode="after")
    def valid_figure_mode(self):
        if self.native and self.vector:
            raise ValueError("figure block cannot combine native and vector")
        return self


class Subfigure(StrictModel):
    id: str | None = Field(default=None, pattern=r"^[\w.-]+$")
    ref: str
    caption: str | None = None
    native: bool = False
    vector: bool = False
    width_inches: PositiveNumber | None = None

    @model_validator(mode="after")
    def valid_subfigure_mode(self):
        if self.native and self.vector:
            raise ValueError("subfigure cannot combine native and vector")
        return self


class FigureGroupBlock(DocumentNode):
    type: Literal["figure_group"]
    subfigures: list[Subfigure] = Field(min_length=2)
    columns: PositiveInt = 2
    caption: str | None = None
    note: str | None = None
    width_inches: PositiveNumber | None = None
    alphabet: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def valid_alphabet(self):
        if self.alphabet is not None:
            if not self.alphabet.isalpha() or len(set(self.alphabet)) != len(self.alphabet):
                raise ValueError("subfigure alphabet must contain unique letters")
            if len(self.subfigures) > len(self.alphabet):
                raise ValueError("not enough letters in subfigure alphabet")
        return self


class PageBreakBlock(DocumentNode):
    type: Literal["page_break"]


class FormulaBlock(DocumentNode):
    type: Literal["formula"]
    format: MathFormat = "unicode"
    expression: str = Field(min_length=1, pattern=r"\S")
    punctuation: Literal[",", ".", ";"] | None = None
    explanations: list[str] = Field(default_factory=list)
    explanations_prefix: str | None = None
    explanations_markup: Literal["markdown"] | None = None
    explanations_math: MathFormat | None = None

    @model_validator(mode="after")
    def check_math(self):
        if self.format == "latex":
            latex_xml(self.expression)
        for line in self.explanations:
            validate_inline_syntax(line, self.explanations_markup, self.explanations_math)
        return self


class CodeBlock(DocumentNode):
    type: Literal["code"]
    code: str | None = None
    content_file: Path | None = None
    language: str | None = None
    caption: str | None = None
    line_numbers: bool = False
    lines_per_page: PositiveInt | None = None
    break_before_lines: list[PositiveInt] = Field(default_factory=list)

    def lines(self) -> list[str]:
        if self.code is None:
            return []
        return self.code.replace("\r\n", "\n").replace("\r", "\n").splitlines()

    def breaks(self, line_count: int):
        if self.lines_per_page:
            return range(self.lines_per_page, line_count, self.lines_per_page)
        return self.break_before_lines

    @model_validator(mode="after")
    def valid_code_block(self):
        if (self.code is None) == (self.content_file is None):
            raise ValueError("code block requires exactly one of code or content_file")
        if self.lines_per_page and self.break_before_lines:
            raise ValueError("cannot combine lines_per_page and break_before_lines")
        if self.break_before_lines != sorted(set(self.break_before_lines)):
            raise ValueError("break_before_lines must be strictly increasing")
        if self.code is not None:
            line_count = len(self.lines())
            if self.break_before_lines and self.break_before_lines[-1] >= line_count:
                raise ValueError("break_before_lines outside code")
        return self


VerticalAlignment = Literal["top", "center", "bottom"]


class FormCell(StrictModel):
    text: str = ""
    column_span: int = Field(default=1, ge=1, le=63)
    row_span: int = Field(default=1, ge=1)
    vertical_alignment: VerticalAlignment | None = None
    signature_line: bool = False
    alignment: Alignment | None = None
    bold: bool | None = None
    italic: bool | None = None
    font_size_pt: PositiveNumber | None = None
    space_before_pt: NonNegativeNumber | None = None
    space_after_pt: NonNegativeNumber | None = None
    markup: Literal["markdown"] | None = None
    math: MathFormat | None = None
    image: Annotated[str, Field(min_length=1)] | None = None
    image_width_cm: PositiveNumber | None = None
    image_height_cm: PositiveNumber | None = None


class FormBlock(DocumentNode):
    type: Literal["form"]
    borders: Literal["grid", "none"] = "none"
    rows: list[Annotated[list[FormCell], Field(min_length=1)]] = Field(min_length=1)
    widths: list[PositiveNumber] | None = None
    width_cm: PositiveNumber | None = None
    padding_cm: NonNegativeNumber | None = None
    alignment: Literal["left", "center", "right"] | None = None
    row_heights_cm: list[PositiveNumber | None] | None = None
    height_rule: Literal["exact", "at_least"] = "at_least"
    markup: Literal["markdown"] | None = None
    math: MathFormat | None = None

    def effective_markup(self, cell: FormCell) -> Literal["markdown"] | None:
        return cell.markup if cell.markup is not None else self.markup

    def effective_math(self, cell: FormCell) -> MathFormat | None:
        return cell.math if cell.math is not None else self.math

    @property
    def columns(self) -> int:
        return sum(cell.column_span for cell in self.rows[0])

    def layout_cells(self) -> list[tuple[int, int, FormCell]]:
        columns = self.columns
        num_rows = len(self.rows)
        occupied: set[tuple[int, int]] = set()
        placements: list[tuple[int, int, FormCell]] = []
        for r, row in enumerate(self.rows):
            col = 0
            for cell in row:
                while (r, col) in occupied:
                    col += 1
                if col + cell.column_span > columns:
                    raise ValueError("form rows must have the same width")
                if r + cell.row_span > num_rows:
                    raise ValueError("form cell row_span exceeds form rows")
                for rr in range(r, r + cell.row_span):
                    for cc in range(col, col + cell.column_span):
                        if (rr, cc) in occupied:
                            raise ValueError(f"overlapping form cells at row {rr}, column {cc}")
                        occupied.add((rr, cc))
                placements.append((r, col, cell))
                col += cell.column_span
            if any((r, c) not in occupied for c in range(columns)):
                raise ValueError("form rows must have the same width")
        return placements

    @model_validator(mode="after")
    def columns_match(self):
        columns = self.columns
        self.layout_cells()
        if self.widths is not None and len(self.widths) != columns:
            raise ValueError("form widths must match row width")
        if self.row_heights_cm is not None and len(self.row_heights_cm) != len(self.rows):
            raise ValueError("row_heights_cm must match the number of form rows")
        if self.height_rule == "exact" and not any(h is not None for h in self.row_heights_cm or []):
            raise ValueError("exact height requires row_heights_cm")
        for row in self.rows:
            for cell in row:
                if cell.text:
                    validate_inline_syntax(cell.text, self.effective_markup(cell), self.effective_math(cell))
        return self

    def validate_for(self, page: DocumentPageStyle) -> None:
        width, height = page.dimensions_cm
        usable_width = width - page.margins.left_cm - page.margins.right_cm
        usable_height = height - page.margins.top_cm - page.margins.bottom_cm
        if self.width_cm and self.width_cm > usable_width + 1e-6:
            raise ValueError("form width exceeds page content width")
        if any(h and h > usable_height + 1e-6 for h in self.row_heights_cm or []):
            raise ValueError("form row exceeds page content height")
        total_width = self.width_cm or usable_width
        if self.widths is not None:
            weight_sum = sum(self.widths)
            min_column_width = min(total_width * w / weight_sum for w in self.widths)
        else:
            min_column_width = total_width / self.columns
        if self.padding_cm and 2 * self.padding_cm >= min_column_width:
            raise ValueError("form padding must leave positive content width")


class BlockquoteBlock(MarkedBlock):
    type: Literal["blockquote"]
    text: str = Field(min_length=1, pattern=r"\S")
    attribution: str | None = None
    math: MathFormat | None = None

    @model_validator(mode="after")
    def inline_syntax(self):
        validate_inline_syntax(self.text, self.markup, self.math)
        if self.attribution:
            validate_inline_syntax(self.attribution, self.markup, self.math)
        return self


CalloutVariant = Literal["note", "tip", "important", "warning", "caution"]
CALLOUT_DEFAULT_TITLES = {
    "note": "Note",
    "tip": "Tip",
    "important": "Important",
    "warning": "Warning",
    "caution": "Caution",
}
CalloutChildBlock = Annotated[
    ParagraphBlock
    | BulletListBlock
    | NumberedListBlock
    | CodeBlock
    | FormulaBlock
    | BlockquoteBlock,
    Field(discriminator="type"),
]


class CalloutBlock(MarkedBlock):
    type: Literal["callout"]
    variant: CalloutVariant = "note"
    title: str | None = None
    text: str | None = None
    content: list[CalloutChildBlock] | None = Field(default=None, min_length=1)
    math: MathFormat | None = None

    @model_validator(mode="after")
    def valid_callout(self):
        if (self.text is None) == (self.content is None):
            raise ValueError("callout block requires exactly one of text or content")
        if self.text is not None:
            if not self.text.strip():
                raise ValueError("callout text must not be empty")
            validate_inline_syntax(self.text, self.markup, self.math)
        if self.title is not None:
            validate_inline_syntax(self.title, self.markup, None)
        return self

    def resolved_title(self) -> str | None:
        if self.title is not None:
            return self.title or None
        return CALLOUT_DEFAULT_TITLES[self.variant]


ContentBlock = Annotated[
    ParagraphBlock
    | HeadingBlock
    | BulletListBlock
    | NumberedListBlock
    | BlockquoteBlock
    | CalloutBlock
    | TableBlock
    | FigureBlock
    | FigureGroupBlock
    | FormulaBlock
    | CodeBlock
    | FormBlock
    | PageBreakBlock,
    Field(discriminator="type"),
]
ContentBlock = extend("block", DocumentNode, ContentBlock)


class SectionMargins(StrictModel):
    left_cm: PositiveNumber | None = None
    right_cm: PositiveNumber | None = None
    top_cm: PositiveNumber | None = None
    bottom_cm: PositiveNumber | None = None


class SectionHeaderFooter(StrictModel):
    enabled: bool | None = None
    left: str | None = None
    center: str | None = None
    right: str | None = None
    logo: HeaderFooterLogo | None = None
    style: DocumentTextStyle | None = None
    show_on_first_page: bool | None = None
    different_odd_even: bool | None = None
    first: HeaderFooterZones | None = None
    even: HeaderFooterZones | None = None
    border_color: HexColor | None = None
    border_width_pt: PositiveNumber | None = None

    @model_validator(mode="after")
    def valid_override(self):
        for value in (self.left, self.center, self.right):
            validate_header_footer_text(value)
        if self.enabled is False and any(
            value is not None for value in (self.left, self.center, self.right, self.logo, self.first, self.even)
        ):
            raise ValueError("cannot specify header/footer content when enabled=false (disabled)")
        if self.different_odd_even is False and self.even is not None:
            raise ValueError("even header/footer requires different_odd_even=true")
        if self.show_on_first_page is False and self.first is not None and self.first.is_active:
            raise ValueError("first header/footer requires show_on_first_page=true")
        return self

    def resolve(self, base: DocumentHeaderFooter) -> DocumentHeaderFooter:
        if self.enabled is False:
            return DocumentHeaderFooter()
        merged = base.model_dump()
        patch = self.model_dump(exclude={"enabled"}, exclude_none=True)
        merged.update(patch)
        if not merged.get("different_odd_even"):
            if "even" in patch and patch["even"] is not None:
                raise ValueError("even header/footer requires different_odd_even=true")
            merged["even"] = None
        if not merged.get("show_on_first_page") and "first" not in patch:
            merged["first"] = None
        return DocumentHeaderFooter.model_validate(merged)


class SectionPage(StrictModel):
    show_number: bool = True
    start: PositiveInt | None = None
    size: PageSize | None = None
    orientation: Literal["portrait", "landscape"] | None = None
    margins: SectionMargins | None = None
    header_distance_cm: NonNegativeNumber | None = None
    footer_distance_cm: NonNegativeNumber | None = None
    vertical_alignment: VerticalAlignment = "top"
    header: SectionHeaderFooter | None = None
    footer: SectionHeaderFooter | None = None

    def layout(self, defaults: DocumentPageStyle) -> DocumentPageStyle:
        overrides = self.model_dump(
            include={"size", "orientation", "header_distance_cm", "footer_distance_cm"},
            exclude_none=True,
        )
        if self.margins:
            overrides["margins"] = defaults.margins.model_dump() | self.margins.model_dump(exclude_none=True)
        return DocumentPageStyle.model_validate(defaults.model_dump() | overrides)

    def resolve_header(self, profile: DocumentStyleProfile, *, first_section: bool = True) -> DocumentHeaderFooter:
        resolved = self.header.resolve(profile.header) if self.header is not None else profile.header
        if not first_section and (self.header is None or self.header.first is None):
            if resolved.first is not None:
                resolved = resolved.model_copy(update={"first": None})
        return resolved

    def resolve_footer(self, profile: DocumentStyleProfile, *, first_section: bool = True) -> DocumentHeaderFooter:
        resolved = self.footer.resolve(profile.footer) if self.footer is not None else profile.footer
        if not first_section and (self.footer is None or self.footer.first is None):
            if resolved.first is not None:
                resolved = resolved.model_copy(update={"first": None})
        return resolved


class SectionBase(DocumentNode):
    title: str | None = None
    template_slot: str | None = Field(default=None, pattern=r"^[\w.-]+$")
    page_break_before: bool = False
    page: SectionPage | None = None


class ContentSection(SectionBase):
    type: Literal["content"]
    title_alignment: Alignment | None = None
    level: int = Field(default=1, ge=1, le=6)
    include_in_toc: bool = True
    numbered: bool | None = None
    appendix_status: str | None = None
    content: list[ContentBlock] | None = None
    content_file: Path | None = None

    @model_validator(mode="after")
    def exactly_one_content_source(self):
        if (self.content is None) == (self.content_file is None):
            raise ValueError("content section requires exactly one of content or content_file")
        if self.appendix_status is not None:
            if self.role != "appendix":
                raise ValueError("appendix_status is only valid for sections with role='appendix'")
            if not self.appendix_status.strip():
                raise ValueError("appendix_status must not be empty")
        return self


class TocSection(SectionBase):
    type: Literal["toc"]
    title: str | None = "Contents"
    min_level: int = Field(default=1, ge=1, le=6)
    max_level: int = Field(default=3, ge=1, le=6)

    @model_validator(mode="after")
    def level_range_is_ordered(self):
        if self.min_level > self.max_level:
            raise ValueError("toc min_level must not exceed max_level")
        return self


class BibliographySection(SectionBase):
    type: Literal["bibliography"]
    title: str | None = "Sources"
    prefix: str = "{number} "

    @model_validator(mode="after")
    def prefix_contains_number(self):
        try:
            fields = list(Formatter().parse(self.prefix))
        except ValueError as error:
            raise ValueError(f"invalid bibliography prefix: {error}") from error
        if not any(field == "number" for _, field, _, _ in fields):
            raise ValueError("bibliography prefix must contain {number}")
        if any(
            field is not None and (field != "number" or spec or conversion)
            for _, field, spec, conversion in fields
        ):
            raise ValueError("bibliography prefix supports only the {number} field")
        return self


class GlossaryEntry(StrictModel):
    term: Annotated[str, Field(pattern=r"\S")]
    definition: Annotated[str, Field(pattern=r"\S")]


class GlossarySection(SectionBase):
    type: Literal["glossary"]
    title: str | None = "Glossary"
    entries: list[GlossaryEntry] | Path = Field(default_factory=list)
    sort: Literal["none", "alphabetical"] = "alphabetical"
    layout: Literal["list", "table"] = "list"

    @model_validator(mode="after")
    def unique_terms(self):
        if isinstance(self.entries, list):
            seen: set[str] = set()
            for entry in self.entries:
                key = entry.term.strip().casefold()
                if key in seen:
                    raise ValueError(f"duplicate glossary term: {entry.term}")
                seen.add(key)
        return self

    def ordered_entries(self) -> list[GlossaryEntry]:
        if not isinstance(self.entries, list):
            raise ValueError("glossary entries must be resolved by load_project")
        if self.sort == "alphabetical":
            return sorted(self.entries, key=lambda entry: entry.term.strip().casefold())
        return list(self.entries)


class ListOfFiguresSection(SectionBase):
    type: Literal["list_of_figures"]
    title: str | None = "List of Figures"
    include_in_toc: bool = False


class ListOfTablesSection(SectionBase):
    type: Literal["list_of_tables"]
    title: str | None = "List of Tables"
    include_in_toc: bool = False


class ListOfListingsSection(SectionBase):
    type: Literal["list_of_listings"]
    title: str | None = "List of Listings"
    include_in_toc: bool = False


DocumentSection = Annotated[
    ContentSection
    | TocSection
    | BibliographySection
    | GlossarySection
    | ListOfFiguresSection
    | ListOfTablesSection
    | ListOfListingsSection,
    Field(discriminator="type"),
]
DocumentSection = extend("section", SectionBase, DocumentSection)


def section_blocks(section: DocumentSection) -> list[ContentBlock]:
    """Only content sections own the core block list. Plugins may use their own content fields."""
    return section.content or [] if isinstance(section, ContentSection) else []


def iter_blocks(blocks) -> list[ContentBlock]:
    """Depth-first walk of blocks, including children inside callout blocks."""
    result = []
    for block in blocks:
        result.append(block)
        if isinstance(block, CalloutBlock) and block.content:
            result.extend(block.content)
    return result


NumberingScope = Literal["off", "global", "chapter"]


class DocumentNumbering(StrictModel):
    headings: bool = False
    chapter_prefix: str = ""
    appendix_in_toc: bool = False
    figures: NumberingScope = "off"
    tables: NumberingScope = "off"
    formulas: NumberingScope = "off"
    listings: NumberingScope = "off"
    figure_label: str = "Рисунок"
    table_label: str = "Таблица"
    table_continuation_label: str = "Продолжение таблицы"
    listing_label: str = "Листинг"
    listing_continuation_label: str = "Продолжение листинга"
    appendix_label: str = "Приложение"
    separator: str = " – "
    alphabet: str = Field(default="АБВГДЕЖИКЛМНПРСТУФХЦШЩЭЮЯ", min_length=1)
    subfigure_alphabet: str = Field(default="абвгдежиклмнпрстуфхцшщэюя", min_length=1)
    subfigure_label_suffix: str = ")"
    subfigure_ref_separator: str = ""
    single_global: bool = False
    link_references: bool = False

    @model_validator(mode="after")
    def unique_letters(self):
        if not self.alphabet.isalpha() or len(set(self.alphabet)) != len(self.alphabet):
            raise ValueError("appendix alphabet must contain unique letters")
        if not self.subfigure_alphabet.isalpha() or len(set(self.subfigure_alphabet)) != len(
            self.subfigure_alphabet
        ):
            raise ValueError("subfigure alphabet must contain unique letters")
        return self


class DocumentConfig(ProjectBase):
    kind: Literal["document"]
    output: Path = Path("document.docx")
    numbering: DocumentNumbering = Field(default_factory=DocumentNumbering)
    metadata: DocumentMetadata = Field(default_factory=DocumentMetadata)
    style_profile: DocumentStyleProfile | Path = Field(
        default_factory=lambda: DocumentStyleProfile(kind="document_style")
    )
    resources: ResourcesConfig = Field(default_factory=ResourcesConfig)
    bibliography_style: BibliographyStyle = Field(default_factory=BibliographyStyle)
    footnotes: dict[
        Annotated[str, Field(pattern=r"^[\w.-]+$")],
        Annotated[str, Field(pattern=r"\S")],
    ] = Field(default_factory=dict)
    references: list[Reference] = Field(default_factory=list)
    sections: list[DocumentSection] = Field(min_length=1)

    @model_validator(mode="after")
    def document_graph_is_consistent(self):
        if self.output.suffix.lower() != ".docx":
            raise ValueError("document output must use .docx extension")
        reference_ids = [reference.id for reference in self.references]
        if len(reference_ids) != len(set(reference_ids)):
            raise ValueError("duplicate reference id")
        for key, note in self.footnotes.items():
            if "{{footnote:" in note:
                raise ValueError(f"nested footnote: {key}")
            if "{{field:" in note:
                raise ValueError(f"page fields are unsupported in footnotes: {key}")
        tables = {table.id: table for table in self.resources.tables}
        figures = {figure.id: figure for figure in self.resources.figures}
        for section_index, section in enumerate(self.sections):
            if section.template_slot and self.base_template is None:
                raise ValueError("template_slot requires a base_template")
            if section.page is not None and isinstance(self.style_profile, DocumentStyleProfile):
                pos = self.style_profile.page_number.position
                if section.page.show_number and pos != "off":
                    is_first = section_index == 0
                    header = section.page.resolve_header(self.style_profile, first_section=is_first)
                    footer = section.page.resolve_footer(self.style_profile, first_section=is_first)
                    pn_on_first = (
                        not is_first
                        or self.style_profile.page_number.show_on_first_page
                        or "show_number" in section.page.model_fields_set
                    )
                    if pos == "header" and (header.has_primary_or_even or (header.has_first and pn_on_first)):
                        raise ValueError(
                            "cannot combine page_number.position='header' with section header; use {{field:page}} in header"
                        )
                    if pos == "footer" and (footer.has_primary_or_even or (footer.has_first and pn_on_first)):
                        raise ValueError(
                            "cannot combine page_number.position='footer' with section footer; use {{field:page}} in footer"
                        )
            for block in section_blocks(section):
                if isinstance(block, TableBlock):
                    if block.ref not in tables:
                        raise ValueError(f"unknown table resource: {block.ref}")
                    block.validate_for(tables[block.ref])
                if isinstance(block, FigureBlock):
                    if block.ref not in figures:
                        raise ValueError(f"unknown figure resource: {block.ref}")
                    if block.native and figures[block.ref].type not in NATIVE_CHARTS:
                        raise ValueError(f"unsupported native chart resource: {block.ref}")
                if isinstance(block, FigureGroupBlock):
                    for sub in block.subfigures:
                        if sub.ref not in figures:
                            raise ValueError(f"unknown figure resource: {sub.ref}")
                        if sub.native and figures[sub.ref].type not in NATIVE_CHARTS:
                            raise ValueError(f"unsupported native chart resource: {sub.ref}")
        return self
