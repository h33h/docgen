"""Reusable DOCX appearance, independent of document composition."""

from typing import Literal

from pydantic import Field, FiniteFloat, PositiveInt, model_validator

from .common import Alignment, StrictModel
from .style_common import (
    FontName,
    HexColor,
    NonNegativeNumber,
    PositiveNumber,
    RoleDefaultsModel,
)


class DocumentTextStyle(StrictModel):
    # None inherits the body style; all fonts and lengths have explicit units.
    font_name: FontName | None = None
    font_size_pt: PositiveNumber | None = None
    color: HexColor | None = None
    bold: bool | None = None
    italic: bool | None = None
    alignment: Alignment | None = None
    line_spacing: PositiveNumber | None = None
    first_line_indent_cm: FiniteFloat | None = None
    space_before_pt: NonNegativeNumber | None = None
    space_after_pt: NonNegativeNumber | None = None
    keep_with_next: bool | None = None
    keep_together: bool | None = None
    widow_control: bool | None = None
    suppress_hyphenation: bool | None = None
    page_break_before: bool | None = None


def _body_style() -> DocumentTextStyle:
    return DocumentTextStyle(
        font_name="Arial",
        font_size_pt=11,
        color="#000000",
        bold=False,
        italic=False,
        alignment=Alignment.LEFT,
        line_spacing=1.15,
        first_line_indent_cm=0,
        space_before_pt=0,
        space_after_pt=0,
        keep_with_next=False,
        keep_together=False,
        widow_control=True,
        page_break_before=False,
    )


def _heading_style(size: float) -> DocumentTextStyle:
    return DocumentTextStyle(
        font_size_pt=size,
        bold=True,
        first_line_indent_cm=0,
        space_before_pt=12,
        space_after_pt=6,
        keep_with_next=True,
        suppress_hyphenation=True,
    )


class DocumentTextStyles(RoleDefaultsModel):
    body: DocumentTextStyle = Field(default_factory=_body_style)
    heading_1: DocumentTextStyle = Field(default_factory=lambda: _heading_style(18))
    heading_2: DocumentTextStyle = Field(default_factory=lambda: _heading_style(16))
    heading_3: DocumentTextStyle = Field(default_factory=lambda: _heading_style(14))
    heading_4: DocumentTextStyle = Field(default_factory=lambda: _heading_style(12))
    heading_5: DocumentTextStyle = Field(default_factory=lambda: _heading_style(11))
    heading_6: DocumentTextStyle = Field(default_factory=lambda: _heading_style(11))
    list: DocumentTextStyle = Field(default_factory=lambda: DocumentTextStyle(alignment=Alignment.LEFT))
    table_cell: DocumentTextStyle = Field(
        default_factory=lambda: DocumentTextStyle(
            alignment=Alignment.LEFT,
            first_line_indent_cm=0,
            line_spacing=1,
            space_before_pt=0,
            space_after_pt=0,
        )
    )
    table_header: DocumentTextStyle = Field(
        default_factory=lambda: DocumentTextStyle(
            bold=True,
            alignment=Alignment.LEFT,
            first_line_indent_cm=0,
            line_spacing=1,
            space_before_pt=0,
            space_after_pt=0,
        )
    )
    table_caption: DocumentTextStyle = Field(
        default_factory=lambda: DocumentTextStyle(
            alignment=Alignment.CENTER,
            first_line_indent_cm=0,
            keep_with_next=True,
        )
    )
    figure_caption: DocumentTextStyle = Field(
        default_factory=lambda: DocumentTextStyle(
            alignment=Alignment.CENTER,
            first_line_indent_cm=0,
        )
    )
    form: DocumentTextStyle = Field(
        default_factory=lambda: DocumentTextStyle(
            alignment=Alignment.LEFT,
            first_line_indent_cm=0,
            line_spacing=1,
            space_before_pt=0,
            space_after_pt=0,
        )
    )
    formula: DocumentTextStyle = Field(
        default_factory=lambda: DocumentTextStyle(
            alignment=Alignment.LEFT,
            first_line_indent_cm=0,
            space_before_pt=12,
            space_after_pt=12,
        )
    )
    toc_entry: DocumentTextStyle = Field(
        default_factory=lambda: DocumentTextStyle(
            alignment=Alignment.LEFT,
            first_line_indent_cm=0,
            keep_together=True,
        )
    )
    appendix_label: DocumentTextStyle = Field(
        default_factory=lambda: DocumentTextStyle(
            alignment=Alignment.RIGHT,
            first_line_indent_cm=0,
            keep_with_next=True,
        )
    )
    bibliography: DocumentTextStyle = Field(default_factory=DocumentTextStyle)
    footnote: DocumentTextStyle = Field(
        default_factory=lambda: DocumentTextStyle(
            alignment=Alignment.LEFT,
            first_line_indent_cm=0,
            line_spacing=1,
            space_before_pt=0,
            space_after_pt=0,
        )
    )
    page_number: DocumentTextStyle = Field(
        default_factory=lambda: DocumentTextStyle(
            alignment=Alignment.CENTER,
            first_line_indent_cm=0,
            space_before_pt=0,
            space_after_pt=0,
        )
    )


class PageMargins(StrictModel):
    left_cm: PositiveNumber = 2
    right_cm: PositiveNumber = 2
    top_cm: PositiveNumber = 2
    bottom_cm: PositiveNumber = 2


PageSize = Literal["A3", "A4", "LETTER"]
_PAGE_SIZE_CM = {"A3": (29.7, 42), "A4": (21, 29.7), "LETTER": (21.59, 27.94)}


class DocumentPageStyle(StrictModel):
    size: PageSize = "A4"
    orientation: Literal["portrait", "landscape"] = "portrait"
    margins: PageMargins = Field(default_factory=PageMargins)
    header_distance_cm: NonNegativeNumber = 0.5
    footer_distance_cm: NonNegativeNumber = 0.5

    @property
    def dimensions_cm(self) -> tuple[float, float]:
        width, height = _PAGE_SIZE_CM[self.size]
        return (height, width) if self.orientation == "landscape" else (width, height)

    @model_validator(mode="after")
    def margins_leave_content_area(self):
        width, height = self.dimensions_cm
        if self.margins.left_cm + self.margins.right_cm >= width:
            raise ValueError("page margins must leave positive content width")
        if self.margins.top_cm + self.margins.bottom_cm >= height:
            raise ValueError("page margins must leave positive content height")
        return self


class DocumentPageNumbers(StrictModel):
    position: Literal["off", "header", "footer"] = "off"
    show_on_first_page: bool = True
    start: PositiveInt = 1


class DocumentListStyle(StrictModel):
    indent_cm: NonNegativeNumber = 1.27
    level_indent_cm: PositiveNumber = 1.27
    hanging_cm: NonNegativeNumber = 0.635
    bullet: str = Field(default="•", min_length=1, max_length=1)
    number_suffix: str = "."

    @model_validator(mode="after")
    def hanging_stays_inside_margin(self):
        if self.hanging_cm > self.indent_cm:
            raise ValueError("list hanging_cm must not exceed indent_cm")
        return self


class DocumentTableStyle(StrictModel):
    borders: Literal["grid", "none"] = "grid"
    header_fill_color: HexColor | None = None


class DocumentFigureStyle(StrictModel):
    width_inches: PositiveNumber = 6
    alignment: Alignment = Alignment.CENTER


class DocumentInlineStyle(StrictModel):
    code_font_name: FontName = "Consolas"
    link_color: HexColor = "#195789"
    link_underline: bool = True


class DocumentStyleProfile(StrictModel):
    kind: Literal["document_style"]
    page: DocumentPageStyle = Field(default_factory=DocumentPageStyle)
    page_number: DocumentPageNumbers = Field(default_factory=DocumentPageNumbers)
    styles: DocumentTextStyles = Field(default_factory=DocumentTextStyles)
    inline: DocumentInlineStyle = Field(default_factory=DocumentInlineStyle)
    lists: DocumentListStyle = Field(default_factory=DocumentListStyle)
    tables: DocumentTableStyle = Field(default_factory=DocumentTableStyle)
    figures: DocumentFigureStyle = Field(default_factory=DocumentFigureStyle)
