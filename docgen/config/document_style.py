"""Reusable DOCX appearance, independent of document composition."""

import json
import re
from pathlib import Path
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
_HEADER_FIELD = re.compile(r"\{\{field:(page|page_count|pages)\}\}")


def validate_header_footer_text(value: str | None) -> None:
    if not value or "{{field:" not in value:
        return
    remainder = _HEADER_FIELD.sub("", value)
    if "{{field:" in remainder:
        raise ValueError("header/footer supports only {{field:page}} and {{field:page_count}}")


LineSpacingRule = Literal["exact", "at_least"]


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
    line_spacing_pt: PositiveNumber | None = None
    line_spacing_rule: LineSpacingRule | None = None
    first_line_indent_cm: FiniteFloat | None = None
    space_before_pt: NonNegativeNumber | None = None
    space_after_pt: NonNegativeNumber | None = None
    keep_with_next: bool | None = None
    keep_together: bool | None = None
    widow_control: bool | None = None
    suppress_hyphenation: bool | None = None
    page_break_before: bool | None = None

    @model_validator(mode="after")
    def valid_line_spacing(self):
        if self.line_spacing is not None and self.line_spacing_pt is not None:
            raise ValueError("cannot combine line_spacing and line_spacing_pt")
        if self.line_spacing_rule is not None and self.line_spacing_pt is None:
            raise ValueError("line_spacing_rule requires line_spacing_pt")
        if self.line_spacing_pt is not None and self.line_spacing_rule is None:
            self.line_spacing_rule = "exact"
        return self


def _merge_text_style_defaults(base: dict, override: dict) -> dict:
    merged = dict(base)
    if override.get("line_spacing_pt") is not None and "line_spacing" not in override:
        merged["line_spacing"] = None
    elif override.get("line_spacing") is not None and "line_spacing_pt" not in override:
        merged["line_spacing_pt"] = None
        if "line_spacing_rule" not in override:
            merged["line_spacing_rule"] = None
    elif "line_spacing_pt" in override and override["line_spacing_pt"] is None and "line_spacing_rule" not in override:
        merged["line_spacing_rule"] = None
    merged.update(override)
    return merged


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
    figure: DocumentTextStyle = DocumentTextStyle(**_STYLES["figure"])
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
    header: DocumentTextStyle = DocumentTextStyle(**_STYLES["header"])
    footer: DocumentTextStyle = DocumentTextStyle(**_STYLES["footer"])
    blockquote: DocumentTextStyle = DocumentTextStyle(**_STYLES["blockquote"])
    blockquote_attribution: DocumentTextStyle = DocumentTextStyle(**_STYLES["blockquote_attribution"])
    callout: DocumentTextStyle = DocumentTextStyle(**_STYLES["callout"])
    callout_title: DocumentTextStyle = DocumentTextStyle(**_STYLES["callout_title"])

    @model_validator(mode="before")
    @classmethod
    def merge_role_defaults(cls, data):
        if not isinstance(data, dict):
            return data
        result = dict(data)
        for name, value in data.items():
            field = cls.model_fields.get(name)
            if field and isinstance(field.default, DocumentTextStyle) and isinstance(value, dict):
                result[name] = _merge_text_style_defaults(field.default.model_dump(), value)
        return result

    def resolved(self, role: str) -> DocumentTextStyle:
        """Resolve Word's Normal style inheritance for non-Word previews."""
        style = getattr(self, role)
        updates = style.model_dump(exclude_none=True)
        if style.line_spacing is not None:
            updates["line_spacing_pt"] = None
            updates["line_spacing_rule"] = None
        elif style.line_spacing_pt is not None:
            updates["line_spacing"] = None
            updates["line_spacing_rule"] = style.line_spacing_rule or "exact"
        return self.body.model_copy(update=updates)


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


class HeaderFooterLogo(StrictModel):
    path: Path
    position: Literal["left", "center", "right"] = "left"
    width_cm: PositiveNumber | None = None
    height_cm: PositiveNumber | None = None


class HeaderFooterZones(StrictModel):
    left: str | None = None
    center: str | None = None
    right: str | None = None
    logo: HeaderFooterLogo | None = None
    style: DocumentTextStyle | None = None

    @property
    def is_active(self) -> bool:
        return bool(self.left) or bool(self.center) or bool(self.right) or self.logo is not None

    @property
    def has_page_field(self) -> bool:
        return any(
            bool(value and _HEADER_FIELD.search(value))
            for value in (self.left, self.center, self.right)
        )

    @model_validator(mode="after")
    def valid_fields(self):
        for value in (self.left, self.center, self.right):
            validate_header_footer_text(value)
        return self

    def mirrored(self) -> "HeaderFooterZones":
        mirrored_logo = None
        if self.logo is not None:
            pos = {"left": "right", "right": "left", "center": "center"}[self.logo.position]
            mirrored_logo = self.logo.model_copy(update={"position": pos})
        return HeaderFooterZones(
            left=self.right,
            center=self.center,
            right=self.left,
            logo=mirrored_logo,
            style=self.style,
        )


class DocumentHeaderFooter(HeaderFooterZones):
    show_on_first_page: bool = _DEFAULT["header"]["show_on_first_page"]
    different_odd_even: bool = _DEFAULT["header"]["different_odd_even"]
    first: HeaderFooterZones | None = None
    even: HeaderFooterZones | None = None
    border_color: HexColor | None = None
    border_width_pt: PositiveNumber | None = None

    @property
    def has_primary_or_even(self) -> bool:
        return super().is_active or (self.even is not None and self.even.is_active)

    @property
    def has_first(self) -> bool:
        return self.first is not None and self.first.is_active

    @property
    def is_active(self) -> bool:
        return self.has_primary_or_even or self.has_first

    @property
    def has_page_field(self) -> bool:
        return (
            super().has_page_field
            or (self.even is not None and self.even.has_page_field)
            or (self.first is not None and self.first.has_page_field)
        )

    def even_zones(self) -> HeaderFooterZones:
        if self.even is not None:
            return self.even
        return self.mirrored()

    @model_validator(mode="after")
    def even_requires_odd_even(self):
        if self.even is not None and not self.different_odd_even:
            raise ValueError("even header/footer requires different_odd_even=true")
        if self.has_first and not self.show_on_first_page:
            raise ValueError("first header/footer requires show_on_first_page=true")
        return self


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
    borders: Literal["grid", "none", "booktabs"] = _DEFAULT["tables"]["borders"]
    border_color: HexColor | None = None
    border_width_pt: PositiveNumber | None = None
    header_fill_color: HexColor | None = None
    zebra_fill_color: HexColor | None = None
    cell_padding_cm: NonNegativeNumber | None = None


class DocumentFigureStyle(StrictModel):
    width_inches: PositiveNumber = _DEFAULT["figures"]["width_inches"]
    alignment: Alignment = Alignment(_DEFAULT["figures"]["alignment"])


class DocumentInlineStyle(StrictModel):
    code_font_name: FontName = _DEFAULT["inline"]["code_font_name"]
    link_color: HexColor = _DEFAULT["inline"]["link_color"]
    link_underline: bool = _DEFAULT["inline"]["link_underline"]


SyntaxTheme = Literal["light", "dark", "monochrome"]


class DocumentCodeStyle(StrictModel):
    background_color: HexColor | None = _DEFAULT["code"]["background_color"]
    border_color: HexColor | None = _DEFAULT["code"]["border_color"]
    border_width_pt: PositiveNumber = _DEFAULT["code"]["border_width_pt"]
    padding_cm: NonNegativeNumber = _DEFAULT["code"]["padding_cm"]
    syntax_highlight: bool = _DEFAULT["code"]["syntax_highlight"]
    syntax_theme: SyntaxTheme = _DEFAULT["code"]["syntax_theme"]


class DocumentBlockquoteStyle(StrictModel):
    indent_cm: NonNegativeNumber = _DEFAULT["blockquote"]["indent_cm"]
    border_color: HexColor = _DEFAULT["blockquote"]["border_color"]
    border_width_pt: PositiveNumber = _DEFAULT["blockquote"]["border_width_pt"]
    background_color: HexColor | None = _DEFAULT["blockquote"]["background_color"]
    padding_cm: NonNegativeNumber = _DEFAULT["blockquote"]["padding_cm"]


class CalloutVariantStyle(StrictModel):
    border_color: HexColor
    background_color: HexColor
    title_color: HexColor | None = None


class DocumentCalloutStyle(RoleDefaultsModel):
    indent_cm: NonNegativeNumber = _DEFAULT["callout"]["indent_cm"]
    border_width_pt: PositiveNumber = _DEFAULT["callout"]["border_width_pt"]
    padding_cm: NonNegativeNumber = _DEFAULT["callout"]["padding_cm"]
    note: CalloutVariantStyle = CalloutVariantStyle(**_DEFAULT["callout"]["note"])
    tip: CalloutVariantStyle = CalloutVariantStyle(**_DEFAULT["callout"]["tip"])
    important: CalloutVariantStyle = CalloutVariantStyle(**_DEFAULT["callout"]["important"])
    warning: CalloutVariantStyle = CalloutVariantStyle(**_DEFAULT["callout"]["warning"])
    caution: CalloutVariantStyle = CalloutVariantStyle(**_DEFAULT["callout"]["caution"])

    def for_variant(self, variant: str) -> CalloutVariantStyle:
        return getattr(self, variant)


StyleLocale = Literal["en", "ru"]
StyleNameKey = Literal[
    "list",
    "table_cell",
    "table_header",
    "table_caption",
    "figure",
    "figure_caption",
    "listing_caption",
    "code",
    "bibliography",
    "glossary",
    "page_number",
    "header",
    "footer",
    "blockquote",
    "blockquote_attribution",
    "callout",
    "callout_title",
    "appendix_label",
    "toc_entry",
    "formula",
    "formula_explanation",
    "form",
    "note",
    "footnote",
    "unlisted_heading_1",
    "unlisted_heading_2",
    "unlisted_heading_3",
    "unlisted_heading_4",
    "unlisted_heading_5",
    "unlisted_heading_6",
    "inline_code",
    "inline_link",
    "inline_linked_code",
    "footnote_reference",
]

STYLE_NAME_PRESETS: dict[str, dict[str, str]] = {
    "en": {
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
        "unlisted_heading_1": "Docgen Unlisted Heading 1",
        "unlisted_heading_2": "Docgen Unlisted Heading 2",
        "unlisted_heading_3": "Docgen Unlisted Heading 3",
        "unlisted_heading_4": "Docgen Unlisted Heading 4",
        "unlisted_heading_5": "Docgen Unlisted Heading 5",
        "unlisted_heading_6": "Docgen Unlisted Heading 6",
        "inline_code": "Docgen Code",
        "inline_link": "Docgen Link",
        "inline_linked_code": "Docgen Linked Code",
        "footnote_reference": "Docgen Footnote Reference",
    },
    "ru": {
        "list": "Пункт списка",
        "table_cell": "Ячейка таблицы",
        "table_header": "Шапка таблицы",
        "table_caption": "Подпись таблицы",
        "figure": "Рисунок",
        "figure_caption": "Подпись рисунка",
        "listing_caption": "Подпись листинга",
        "code": "Блок кода",
        "bibliography": "Запись библиографии",
        "glossary": "Глоссарий",
        "page_number": "Нумерация страниц",
        "header": "Колонтитул верхний",
        "footer": "Колонтитул нижний",
        "blockquote": "Цитата (блок)",
        "blockquote_attribution": "Источник цитаты",
        "callout": "Врезка",
        "callout_title": "Заголовок врезки",
        "appendix_label": "Обозначение приложения",
        "toc_entry": "Строка оглавления",
        "formula": "Формула",
        "formula_explanation": "Пояснение к формуле",
        "form": "Бланк",
        "note": "Примечание",
        "footnote": "Сноска (текст)",
        "unlisted_heading_1": "Заголовок без оглавления 1",
        "unlisted_heading_2": "Заголовок без оглавления 2",
        "unlisted_heading_3": "Заголовок без оглавления 3",
        "unlisted_heading_4": "Заголовок без оглавления 4",
        "unlisted_heading_5": "Заголовок без оглавления 5",
        "unlisted_heading_6": "Заголовок без оглавления 6",
        "inline_code": "Встроенный код",
        "inline_link": "Гиперссылка текста",
        "inline_linked_code": "Код со ссылкой",
        "footnote_reference": "Сноска (знак)",
    },
}

_RESERVED_BUILTIN_NAMES = frozenset({"normal", *(f"heading {i}" for i in range(1, 7))})
_INLINE_KEYS = {
    (True, False): "inline_code",
    (False, True): "inline_link",
    (True, True): "inline_linked_code",
}


class DocumentStyleProfile(RootConfigModel):
    kind: Literal["document_style"]
    style_locale: StyleLocale = "en"
    style_names: dict[StyleNameKey, Annotated[str, Field(min_length=1, pattern=r"\S")]] = Field(
        default_factory=dict
    )
    page: DocumentPageStyle = Field(default_factory=DocumentPageStyle)
    page_number: DocumentPageNumbers = Field(default_factory=DocumentPageNumbers)
    header: DocumentHeaderFooter = Field(default_factory=DocumentHeaderFooter)
    footer: DocumentHeaderFooter = Field(default_factory=DocumentHeaderFooter)
    styles: DocumentTextStyles = Field(default_factory=DocumentTextStyles)
    inline: DocumentInlineStyle = Field(default_factory=DocumentInlineStyle)
    lists: DocumentListStyle = Field(default_factory=DocumentListStyle)
    tables: DocumentTableStyle = Field(default_factory=DocumentTableStyle)
    figures: DocumentFigureStyle = Field(default_factory=DocumentFigureStyle)
    code: DocumentCodeStyle = Field(default_factory=DocumentCodeStyle)
    blockquote: DocumentBlockquoteStyle = Field(default_factory=DocumentBlockquoteStyle)
    callout: DocumentCalloutStyle = Field(default_factory=DocumentCalloutStyle)

    def resolved_style_names(self) -> dict[str, str]:
        names = dict(STYLE_NAME_PRESETS[self.style_locale])
        for key, value in self.style_names.items():
            names[key] = value.strip()
        return names

    def style_name(self, role: str) -> str:
        if role == "body":
            return "Normal"
        if role.startswith("heading_") and role[8:].isdigit():
            return f"Heading {role[8:]}"
        if role in self.style_names:
            return self.style_names[role].strip()
        return STYLE_NAME_PRESETS[self.style_locale][role]

    def heading_style_name(self, level: int, include_in_toc: bool = True) -> str:
        if include_in_toc:
            return f"Heading {level}"
        return self.style_name(f"unlisted_heading_{level}")

    def inline_style_name(self, code: bool, link: bool) -> str | None:
        key = _INLINE_KEYS.get((code, link))
        return self.style_name(key) if key is not None else None

    @model_validator(mode="after")
    def unique_custom_style_names(self):
        resolved = self.resolved_style_names()
        seen: dict[str, str] = {}
        for key, name in resolved.items():
            folded = name.casefold()
            if folded in _RESERVED_BUILTIN_NAMES:
                raise ValueError(f"style_names.{key}: {name!r} is a reserved built-in Word style name")
            if folded in seen:
                raise ValueError(
                    f"duplicate Word style name {name!r} for roles {seen[folded]!r} and {key!r}"
                )
            seen[folded] = key
        return self

    @model_validator(mode="after")
    def header_footer_compatible_with_page_number(self):
        if self.page_number.position == "header" and (
            self.header.has_primary_or_even
            or (self.header.has_first and self.page_number.show_on_first_page)
        ):
            raise ValueError(
                "cannot combine page_number.position='header' with header; use {{field:page}} in header"
            )
        if self.page_number.position == "footer" and (
            self.footer.has_primary_or_even
            or (self.footer.has_first and self.page_number.show_on_first_page)
        ):
            raise ValueError(
                "cannot combine page_number.position='footer' with footer; use {{field:page}} in footer"
            )
        return self
