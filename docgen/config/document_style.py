"""Reusable DOCX appearance, independent of document composition."""

import json
from typing import Annotated, Literal

from pydantic import Field, FiniteFloat, PositiveInt, model_validator

from .common import Alignment, RootConfigModel, StrictModel
from .style_common import (
    PROFILE_DIR,
    FontName,
    HexColor,
    NonNegativeNumber,
    PositiveNumber,
    RoleDefaultsModel,
)

_DEFAULT = json.loads((PROFILE_DIR / "document.json").read_text(encoding="utf-8"))
_STYLES = _DEFAULT["styles"]


class DocumentTextStyle(StrictModel):
    # None inherits the body style; all fonts and lengths have explicit units.
    font_name: FontName | None = None
    font_size_pt: PositiveNumber | None = None
    color: HexColor | None = None
    bold: bool | None = None
    italic: bool | None = None
    all_caps: bool | None = None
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


class DocumentTextStyles(RoleDefaultsModel):
    body: DocumentTextStyle = DocumentTextStyle(**_STYLES["body"])
    heading_1: DocumentTextStyle = DocumentTextStyle(**_STYLES["heading_1"])
    heading_2: DocumentTextStyle = DocumentTextStyle(**_STYLES["heading_2"])
    heading_3: DocumentTextStyle = DocumentTextStyle(**_STYLES["heading_3"])
    heading_4: DocumentTextStyle = DocumentTextStyle(**_STYLES["heading_4"])
    heading_5: DocumentTextStyle = DocumentTextStyle(**_STYLES["heading_5"])
    heading_6: DocumentTextStyle = DocumentTextStyle(**_STYLES["heading_6"])
    list: DocumentTextStyle = DocumentTextStyle(**_STYLES["list"])
    table_cell: DocumentTextStyle = DocumentTextStyle(**_STYLES["table_cell"])
    table_header: DocumentTextStyle = DocumentTextStyle(**_STYLES["table_header"])
    table_caption: DocumentTextStyle = DocumentTextStyle(**_STYLES["table_caption"])
    figure_caption: DocumentTextStyle = DocumentTextStyle(**_STYLES["figure_caption"])
    listing_caption: DocumentTextStyle = DocumentTextStyle(**_STYLES["listing_caption"])
    code: DocumentTextStyle = DocumentTextStyle(**_STYLES["code"])
    form: DocumentTextStyle = DocumentTextStyle(**_STYLES["form"])
    formula: DocumentTextStyle = DocumentTextStyle(**_STYLES["formula"])
    formula_explanation: DocumentTextStyle = DocumentTextStyle(**_STYLES["formula_explanation"])
    toc_entry: DocumentTextStyle = DocumentTextStyle(**_STYLES["toc_entry"])
    appendix_label: DocumentTextStyle = DocumentTextStyle(**_STYLES["appendix_label"])
    bibliography: DocumentTextStyle = DocumentTextStyle(**_STYLES["bibliography"])
    glossary: DocumentTextStyle = DocumentTextStyle(**_STYLES["glossary"])
    note: DocumentTextStyle = DocumentTextStyle(**_STYLES["note"])
    footnote: DocumentTextStyle = DocumentTextStyle(**_STYLES["footnote"])
    page_number: DocumentTextStyle = DocumentTextStyle(**_STYLES["page_number"])

    def resolved(self, role: str) -> DocumentTextStyle:
        """Resolve Word's Normal style inheritance for non-Word previews."""
        style = getattr(self, role)
        return self.body.model_copy(update=style.model_dump(exclude_none=True))


class PageMargins(StrictModel):
    left_cm: PositiveNumber = _DEFAULT["page"]["margins"]["left_cm"]
    right_cm: PositiveNumber = _DEFAULT["page"]["margins"]["right_cm"]
    top_cm: PositiveNumber = _DEFAULT["page"]["margins"]["top_cm"]
    bottom_cm: PositiveNumber = _DEFAULT["page"]["margins"]["bottom_cm"]


PageSize = Literal["A3", "A4", "LETTER"]
_PAGE_SIZE_CM = {"A3": (29.7, 42), "A4": (21, 29.7), "LETTER": (21.59, 27.94)}


class DocumentPageStyle(StrictModel):
    size: PageSize = _DEFAULT["page"]["size"]
    orientation: Literal["portrait", "landscape"] = _DEFAULT["page"]["orientation"]
    margins: PageMargins = Field(default_factory=PageMargins)
    header_distance_cm: NonNegativeNumber = _DEFAULT["page"]["header_distance_cm"]
    footer_distance_cm: NonNegativeNumber = _DEFAULT["page"]["footer_distance_cm"]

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
    position: Literal["off", "header", "footer"] = _DEFAULT["page_number"]["position"]
    show_on_first_page: bool = _DEFAULT["page_number"]["show_on_first_page"]
    start: PositiveInt = _DEFAULT["page_number"]["start"]


ListNumberFormat = Literal["decimal", "letter"]


def _validate_alphabet(alphabet: str) -> None:
    if not alphabet.isalpha() or len(set(alphabet)) != len(alphabet):
        raise ValueError("list letter_alphabet must contain unique letters")


class DocumentListLevelStyle(StrictModel):
    bullet: str | None = Field(default=None, min_length=1, max_length=1)
    number_format: ListNumberFormat | None = None
    number_suffix: str | None = None
    letter_alphabet: str | None = Field(default=None, min_length=1)
    letter_suffix: str | None = None

    @model_validator(mode="after")
    def valid_alphabet(self):
        if self.letter_alphabet is not None:
            _validate_alphabet(self.letter_alphabet)
        return self


class DocumentListStyle(StrictModel):
    indent_cm: NonNegativeNumber = _DEFAULT["lists"]["indent_cm"]
    level_indent_cm: PositiveNumber = _DEFAULT["lists"]["level_indent_cm"]
    hanging_cm: NonNegativeNumber = _DEFAULT["lists"]["hanging_cm"]
    bullet: str = Field(default=_DEFAULT["lists"]["bullet"], min_length=1, max_length=1)
    number_format: ListNumberFormat = _DEFAULT["lists"]["number_format"]
    number_suffix: str = _DEFAULT["lists"]["number_suffix"]
    letter_alphabet: str = Field(default=_DEFAULT["lists"]["letter_alphabet"], min_length=1)
    letter_suffix: str = _DEFAULT["lists"]["letter_suffix"]
    levels: dict[Annotated[int, Field(ge=0, le=8)], DocumentListLevelStyle] = Field(default_factory=dict)

    @model_validator(mode="after")
    def hanging_stays_inside_margin(self):
        if self.hanging_cm > self.indent_cm:
            raise ValueError("list hanging_cm must not exceed indent_cm")
        _validate_alphabet(self.letter_alphabet)
        return self

    def level_bullet(self, level: int) -> str:
        override = self.levels.get(level)
        return override.bullet if override and override.bullet is not None else self.bullet

    def level_number_format(self, level: int) -> ListNumberFormat:
        override = self.levels.get(level)
        return override.number_format if override and override.number_format is not None else self.number_format

    def level_number_suffix(self, level: int) -> str:
        override = self.levels.get(level)
        return override.number_suffix if override and override.number_suffix is not None else self.number_suffix

    def level_letter_alphabet(self, level: int) -> str:
        override = self.levels.get(level)
        return (
            override.letter_alphabet
            if override and override.letter_alphabet is not None
            else self.letter_alphabet
        )

    def level_letter_suffix(self, level: int) -> str:
        override = self.levels.get(level)
        return override.letter_suffix if override and override.letter_suffix is not None else self.letter_suffix


class DocumentTableStyle(StrictModel):
    borders: Literal["grid", "none"] = _DEFAULT["tables"]["borders"]
    header_fill_color: HexColor | None = None


class DocumentFigureStyle(StrictModel):
    width_inches: PositiveNumber = _DEFAULT["figures"]["width_inches"]
    alignment: Alignment = Alignment(_DEFAULT["figures"]["alignment"])


class DocumentInlineStyle(StrictModel):
    code_font_name: FontName = _DEFAULT["inline"]["code_font_name"]
    link_color: HexColor = _DEFAULT["inline"]["link_color"]
    link_underline: bool = _DEFAULT["inline"]["link_underline"]


class DocumentStyleProfile(RootConfigModel):
    kind: Literal["document_style"]
    page: DocumentPageStyle = Field(default_factory=DocumentPageStyle)
    page_number: DocumentPageNumbers = Field(default_factory=DocumentPageNumbers)
    styles: DocumentTextStyles = Field(default_factory=DocumentTextStyles)
    inline: DocumentInlineStyle = Field(default_factory=DocumentInlineStyle)
    lists: DocumentListStyle = Field(default_factory=DocumentListStyle)
    tables: DocumentTableStyle = Field(default_factory=DocumentTableStyle)
    figures: DocumentFigureStyle = Field(default_factory=DocumentFigureStyle)
