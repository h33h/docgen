"""Reusable PPTX typography, palette, variants, chrome, and relative slide geometry."""

import json
from pathlib import Path
from string import Formatter
from typing import Annotated, Literal

from pydantic import Field, model_validator

from docgen.highlight import SyntaxTheme

from .common import Alignment, RootConfigModel, StrictModel
from .style_common import (
    PROFILE_DIR,
    FontName,
    HexColor,
    NonNegativeNumber,
    PositiveNumber,
    RoleDefaultsModel,
)

_DEFAULT = json.loads((PROFILE_DIR / "presentation.json").read_text(encoding="utf-8"))
_STYLES = _DEFAULT["styles"]
_LAYOUT = _DEFAULT["layout"]
_PRESETS = _LAYOUT["presets"]
_CODE = _DEFAULT["code"]
_SLIDE_NUMBER = _DEFAULT["slide_number"]
_FOOTER = _DEFAULT["footer"]
_LOGO = _DEFAULT["logo"]
_PROGRESS_BAR = _DEFAULT["progress_bar"]
_SECTION_HEADER = _DEFAULT["section_header"]

Fraction = Annotated[NonNegativeNumber, Field(le=1)]
PositiveFraction = Annotated[PositiveNumber, Field(le=1)]


class SlideBox(StrictModel):
    x: Fraction
    y: Fraction
    width: PositiveFraction
    height: PositiveFraction

    @model_validator(mode="after")
    def fits_slide(self):
        if self.x + self.width > 1 + 1e-9 or self.y + self.height > 1 + 1e-9:
            raise ValueError("layout box must fit inside the slide")
        return self

    def inside(self, parent: "SlideBox") -> "SlideBox":
        """A child box uses fractions of the enclosing panel."""
        return SlideBox(
            x=parent.x + self.x * parent.width,
            y=parent.y + self.y * parent.height,
            width=self.width * parent.width,
            height=self.height * parent.height,
        )


class PresentationTextStyle(StrictModel):
    font_name: FontName | None = None
    font_size_pt: Annotated[PositiveNumber, Field(ge=1, le=4000)] = _STYLES["body"]["font_size_pt"]
    color: HexColor | None = None
    color_role: Literal["text", "title", "accent"] = _STYLES["body"]["color_role"]
    bold: bool = _STYLES["body"]["bold"]
    italic: bool = _STYLES["body"]["italic"]
    alignment: Alignment = Alignment(_STYLES["body"]["alignment"])
    line_spacing: Annotated[PositiveNumber, Field(le=132)] = _STYLES["body"]["line_spacing"]
    space_after_pt: Annotated[NonNegativeNumber, Field(le=1584)] = _STYLES["body"]["space_after_pt"]


class PresentationTextStyles(RoleDefaultsModel):
    title: PresentationTextStyle = PresentationTextStyle(**_STYLES["title"])
    body: PresentationTextStyle = PresentationTextStyle(**_STYLES["body"])
    subtitle: PresentationTextStyle = PresentationTextStyle(**_STYLES["subtitle"])
    bullets: PresentationTextStyle = PresentationTextStyle(**_STYLES["bullets"])
    column_title: PresentationTextStyle = PresentationTextStyle(**_STYLES["column_title"])
    table_header: PresentationTextStyle = PresentationTextStyle(**_STYLES["table_header"])
    table_cell: PresentationTextStyle = PresentationTextStyle(**_STYLES["table_cell"])
    caption: PresentationTextStyle = PresentationTextStyle(**_STYLES["caption"])
    cover_title: PresentationTextStyle = PresentationTextStyle(**_STYLES["cover_title"])
    cover_details: PresentationTextStyle = PresentationTextStyle(**_STYLES["cover_details"])
    closing_title: PresentationTextStyle = PresentationTextStyle(**_STYLES["closing_title"])
    closing_subtitle: PresentationTextStyle = PresentationTextStyle(**_STYLES["closing_subtitle"])
    metric_value: PresentationTextStyle = PresentationTextStyle(**_STYLES["metric_value"])
    metric_label: PresentationTextStyle = PresentationTextStyle(**_STYLES["metric_label"])
    metric_detail: PresentationTextStyle = PresentationTextStyle(**_STYLES["metric_detail"])
    step_label: PresentationTextStyle = PresentationTextStyle(**_STYLES["step_label"])
    step_title: PresentationTextStyle = PresentationTextStyle(**_STYLES["step_title"])
    step_detail: PresentationTextStyle = PresentationTextStyle(**_STYLES["step_detail"])
    quote: PresentationTextStyle = PresentationTextStyle(**_STYLES["quote"])
    attribution: PresentationTextStyle = PresentationTextStyle(**_STYLES["attribution"])
    slide_number: PresentationTextStyle = PresentationTextStyle(**_STYLES["slide_number"])
    footer: PresentationTextStyle = PresentationTextStyle(**_STYLES["footer"])
    section_header: PresentationTextStyle = PresentationTextStyle(**_STYLES["section_header"])
    divider_number: PresentationTextStyle = PresentationTextStyle(**_STYLES["divider_number"])
    divider_title: PresentationTextStyle = PresentationTextStyle(**_STYLES["divider_title"])
    divider_subtitle: PresentationTextStyle = PresentationTextStyle(**_STYLES["divider_subtitle"])
    formula: PresentationTextStyle = PresentationTextStyle(**_STYLES["formula"])
    code: PresentationTextStyle = PresentationTextStyle(**_STYLES["code"])


class PresentationCodeStyle(RoleDefaultsModel):
    background_color: HexColor | None = _CODE["background_color"]
    border_color: HexColor | None = _CODE["border_color"]
    border_width_pt: Annotated[NonNegativeNumber, Field(le=24)] = _CODE["border_width_pt"]
    syntax_highlight: bool = _CODE["syntax_highlight"]
    syntax_theme: SyntaxTheme = _CODE["syntax_theme"]


class SlideVariant(StrictModel):
    background_color: HexColor | None = None
    text_color: HexColor | None = None
    title_color: HexColor | None = None
    accent_color: HexColor | None = None
    card_fill_color: HexColor | None = None
    card_border_color: HexColor | None = None


class SlideNumberStyle(RoleDefaultsModel):
    enabled: bool = _SLIDE_NUMBER["enabled"]
    format: str = _SLIDE_NUMBER["format"]
    box: SlideBox = SlideBox(**_SLIDE_NUMBER["box"])
    show_on_first: bool = _SLIDE_NUMBER["show_on_first"]
    show_on_last: bool = _SLIDE_NUMBER["show_on_last"]

    @model_validator(mode="after")
    def valid_format(self):
        for _, field_name, _, conversion in Formatter().parse(self.format):
            if field_name is None:
                continue
            if field_name not in {"number", "total"} or conversion is not None:
                raise ValueError("slide_number.format may only use {number} and {total}")
        self.format.format(number=1, total=1)
        return self

    def render(self, number: int, total: int) -> str:
        return self.format.format(number=number, total=total)


class FooterStyle(RoleDefaultsModel):
    text: str | None = _FOOTER["text"]
    box: SlideBox = SlideBox(**_FOOTER["box"])
    show_on_first: bool = _FOOTER["show_on_first"]
    show_on_last: bool = _FOOTER["show_on_last"]


class LogoStyle(RoleDefaultsModel):
    path: Path | None = _LOGO["path"]
    box: SlideBox = SlideBox(**_LOGO["box"])
    show_on_first: bool = _LOGO["show_on_first"]
    show_on_last: bool = _LOGO["show_on_last"]


class ProgressBarStyle(RoleDefaultsModel):
    enabled: bool = _PROGRESS_BAR["enabled"]
    position: Literal["top", "bottom"] = _PROGRESS_BAR["position"]
    height: Annotated[PositiveNumber, Field(le=0.1)] = _PROGRESS_BAR["height"]
    color: HexColor | None = _PROGRESS_BAR["color"]
    track_color: HexColor | None = _PROGRESS_BAR["track_color"]
    show_on_first: bool = _PROGRESS_BAR["show_on_first"]
    show_on_last: bool = _PROGRESS_BAR["show_on_last"]


class SectionHeaderStyle(RoleDefaultsModel):
    enabled: bool = _SECTION_HEADER["enabled"]
    box: SlideBox = SlideBox(**_SECTION_HEADER["box"])
    show_on_first: bool = _SECTION_HEADER["show_on_first"]
    show_on_last: bool = _SECTION_HEADER["show_on_last"]


class PresetLayout(RoleDefaultsModel):
    """Gaps in slide fractions, local boxes in fractions of a grid cell."""

    gap_x: Fraction = _PRESETS["gap_x"]
    gap_y: Fraction = _PRESETS["gap_y"]
    metrics_columns: int = Field(default=_PRESETS["metrics_columns"], ge=1, strict=True)
    steps_columns: int = Field(default=_PRESETS["steps_columns"], ge=1, strict=True)
    media_columns: int = Field(default=_PRESETS["media_columns"], ge=1, strict=True)
    caption_height: PositiveFraction = _PRESETS["caption_height"]
    metric_value: SlideBox = SlideBox(**_PRESETS["metric_value"])
    metric_label: SlideBox = SlideBox(**_PRESETS["metric_label"])
    metric_detail: SlideBox = SlideBox(**_PRESETS["metric_detail"])
    step_label: SlideBox = SlideBox(**_PRESETS["step_label"])
    step_rule: SlideBox = SlideBox(**_PRESETS["step_rule"])
    step_title: SlideBox = SlideBox(**_PRESETS["step_title"])
    step_detail: SlideBox = SlideBox(**_PRESETS["step_detail"])
    quote: SlideBox = SlideBox(**_PRESETS["quote"])
    attribution: SlideBox = SlideBox(**_PRESETS["attribution"])

    def cells(self, box: SlideBox, count: int, columns: int):
        columns = min(columns, count)
        rows = (count + columns - 1) // columns
        width = (box.width - (columns - 1) * self.gap_x) / columns
        height = (box.height - (rows - 1) * self.gap_y) / rows
        if width <= 0 or height <= 0:
            raise ValueError("grid gaps leave no space for slide items")
        for i in range(count):
            yield SlideBox(
                x=box.x + (i % columns) * (width + self.gap_x),
                y=box.y + (i // columns) * (height + self.gap_y),
                width=width,
                height=height,
            )


class PresentationLayout(RoleDefaultsModel):
    presets: PresetLayout = Field(default_factory=PresetLayout)
    title: SlideBox = SlideBox(**_LAYOUT["title"])
    subtitle: SlideBox = SlideBox(**_LAYOUT["subtitle"])
    content: SlideBox = SlideBox(**_LAYOUT["content"])
    content_with_subtitle: SlideBox = SlideBox(**_LAYOUT["content_with_subtitle"])
    caption: SlideBox = SlideBox(**_LAYOUT["caption"])
    cover_title: SlideBox = SlideBox(**_LAYOUT["cover_title"])
    cover_details: SlideBox = SlideBox(**_LAYOUT["cover_details"])
    closing_title: SlideBox = SlideBox(**_LAYOUT["closing_title"])
    closing_subtitle: SlideBox = SlideBox(**_LAYOUT["closing_subtitle"])
    divider_number: SlideBox = SlideBox(**_LAYOUT["divider_number"])
    divider_title: SlideBox = SlideBox(**_LAYOUT["divider_title"])
    divider_subtitle: SlideBox = SlideBox(**_LAYOUT["divider_subtitle"])
    column_gap: Fraction = _LAYOUT["column_gap"]
    column_title_height: PositiveFraction = _LAYOUT["column_title_height"]
    column_title_gap: Fraction = _LAYOUT["column_title_gap"]
    compositions: dict[str, Annotated[dict[str, SlideBox], Field(min_length=1)]] = Field(default_factory=dict)

    def slots(self, name: str) -> dict[str, SlideBox]:
        if name in self.compositions:
            return self.compositions[name]
        if name == "single":
            return {"content": self.content}
        if name == "two-columns":
            return self.columns()
        raise ValueError(f"unknown composition layout: {name}")

    def columns(self, with_titles: bool = False) -> dict[str, SlideBox]:
        width = (self.content.width - self.column_gap) / 2
        offset = self.column_title_height + self.column_title_gap if with_titles else 0
        return {
            name: SlideBox(
                x=self.content.x + index * (width + self.column_gap),
                y=self.content.y + offset,
                width=width,
                height=self.content.height - offset,
            )
            for index, name in enumerate(("left", "right"))
        }

    @model_validator(mode="after")
    def columns_have_content_area(self):
        if self.column_gap >= self.content.width:
            raise ValueError("column_gap must leave positive column width")
        if self.column_title_height + self.column_title_gap >= self.content.height:
            raise ValueError("column titles must leave positive content height")
        return self


def _blend_hex(fg_hex: str, bg_hex: str, alpha: float = 0.16) -> str:
    fr, fg, fb = int(fg_hex[1:3], 16), int(fg_hex[3:5], 16), int(fg_hex[5:7], 16)
    br, bg, bb = int(bg_hex[1:3], 16), int(bg_hex[3:5], 16), int(bg_hex[5:7], 16)
    r = round(fr * alpha + br * (1 - alpha))
    g = round(fg * alpha + bg * (1 - alpha))
    b = round(fb * alpha + bb * (1 - alpha))
    return f"#{r:02X}{g:02X}{b:02X}"


class PresentationStyleProfile(RootConfigModel):
    kind: Literal["presentation_style"]
    slide_width_inches: Annotated[PositiveNumber, Field(ge=1, le=56)] = _DEFAULT["slide_width_inches"]
    slide_height_inches: Annotated[PositiveNumber, Field(ge=1, le=56)] = _DEFAULT["slide_height_inches"]
    font_name: FontName = _DEFAULT["font_name"]
    background_color: HexColor = _DEFAULT["background_color"]
    text_color: HexColor = _DEFAULT["text_color"]
    title_color: HexColor = _DEFAULT["title_color"]
    accent_color: HexColor = _DEFAULT["accent_color"]
    table_header_fill_color: HexColor = _DEFAULT["table_header_fill_color"]
    table_cell_fill_color: HexColor = _DEFAULT["table_cell_fill_color"]
    card_fill_color: HexColor | None = _DEFAULT["card_fill_color"]
    card_border_color: HexColor | None = _DEFAULT["card_border_color"]
    card_border_width_pt: Annotated[NonNegativeNumber, Field(le=24)] = _DEFAULT["card_border_width_pt"]
    card_accent_bar: bool = _DEFAULT["card_accent_bar"]
    variants: dict[str, SlideVariant] = Field(default_factory=dict)
    text_margin_inches: NonNegativeNumber = _DEFAULT["text_margin_inches"]
    bullet: str = Field(default=_DEFAULT["bullet"], min_length=1, max_length=1)
    styles: PresentationTextStyles = Field(default_factory=PresentationTextStyles)
    code: PresentationCodeStyle = Field(default_factory=PresentationCodeStyle)
    slide_number: SlideNumberStyle = Field(default_factory=SlideNumberStyle)
    footer: FooterStyle = Field(default_factory=FooterStyle)
    logo: LogoStyle = Field(default_factory=LogoStyle)
    progress_bar: ProgressBarStyle = Field(default_factory=ProgressBarStyle)
    section_header: SectionHeaderStyle = Field(default_factory=SectionHeaderStyle)
    layout: PresentationLayout = Field(default_factory=PresentationLayout)

    @property
    def has_cards(self) -> bool:
        return self.card_fill_color is not None or self.card_border_color is not None or self.card_accent_bar

    def color(self, role: str) -> str:
        style = getattr(self.styles, role)
        return style.color or getattr(self, f"{style.color_role}_color")

    def highlight_fill_color(self) -> str:
        return _blend_hex(self.accent_color, self.table_cell_fill_color, alpha=0.18)

    def for_variant(self, name: str | None) -> "PresentationStyleProfile":
        if name is None:
            return self
        variant = self.variants.get(name)
        if variant is None:
            raise ValueError(f"unknown slide variant: {name!r}")
        updates = variant.model_dump(exclude_none=True)
        return self.model_copy(update=updates) if updates else self

    @model_validator(mode="after")
    def text_margins_leave_content_area(self):
        boxes = {}
        for name in type(self.layout).model_fields:
            box = getattr(self.layout, name)
            if isinstance(box, SlideBox):
                boxes[name] = box
        for layout, slots in self.layout.compositions.items():
            for name, box in slots.items():
                boxes[f"compositions.{layout}.{name}"] = box
        if self.slide_number.enabled:
            boxes["slide_number"] = self.slide_number.box
        if self.footer.text:
            boxes["footer"] = self.footer.box
        if self.section_header.enabled:
            boxes["section_header"] = self.section_header.box
        for name, box in boxes.items():
            available = min(box.width * self.slide_width_inches, box.height * self.slide_height_inches)
            if 2 * self.text_margin_inches >= available:
                raise ValueError(f"text margins leave no content area in layout.{name}")
        column_width = (self.layout.content.width - self.layout.column_gap) / 2 * self.slide_width_inches
        column_height = (
            self.layout.content.height - self.layout.column_title_height - self.layout.column_title_gap
        ) * self.slide_height_inches
        column_title_height = self.layout.column_title_height * self.slide_height_inches
        if 2 * self.text_margin_inches >= min(column_width, column_height, column_title_height):
            raise ValueError("text margins leave no content area in columns")
        return self
