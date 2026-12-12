"""Reusable PPTX typography, palette and relative slide geometry."""

from typing import Annotated, Literal

from pydantic import Field, model_validator

from .common import Alignment, StrictModel
from .style_common import (
    FontName,
    HexColor,
    NonNegativeNumber,
    PositiveNumber,
    RoleDefaultsModel,
)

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
    font_size_pt: Annotated[PositiveNumber, Field(ge=1, le=4000)] = 22
    color: HexColor | None = None
    bold: bool = False
    italic: bool = False
    alignment: Alignment = Alignment.LEFT
    line_spacing: Annotated[PositiveNumber, Field(le=132)] = 1
    space_after_pt: Annotated[NonNegativeNumber, Field(le=1584)] = 0


class PresentationTextStyles(RoleDefaultsModel):
    title: PresentationTextStyle = Field(
        default_factory=lambda: PresentationTextStyle(
            font_size_pt=30,
            bold=True,
            alignment=Alignment.CENTER,
        )
    )
    body: PresentationTextStyle = Field(default_factory=PresentationTextStyle)
    subtitle: PresentationTextStyle = Field(
        default_factory=lambda: PresentationTextStyle(font_size_pt=18, alignment=Alignment.CENTER)
    )
    bullets: PresentationTextStyle = Field(default_factory=lambda: PresentationTextStyle(space_after_pt=10))
    column_title: PresentationTextStyle = Field(
        default_factory=lambda: PresentationTextStyle(font_size_pt=20, bold=True, alignment=Alignment.CENTER)
    )
    table_header: PresentationTextStyle = Field(
        default_factory=lambda: PresentationTextStyle(font_size_pt=16, bold=True)
    )
    table_cell: PresentationTextStyle = Field(default_factory=lambda: PresentationTextStyle(font_size_pt=16))
    caption: PresentationTextStyle = Field(
        default_factory=lambda: PresentationTextStyle(font_size_pt=15, alignment=Alignment.CENTER)
    )
    cover_title: PresentationTextStyle = Field(
        default_factory=lambda: PresentationTextStyle(font_size_pt=38, bold=True, alignment=Alignment.CENTER)
    )
    cover_details: PresentationTextStyle = Field(
        default_factory=lambda: PresentationTextStyle(font_size_pt=21, alignment=Alignment.CENTER)
    )
    closing_title: PresentationTextStyle = Field(
        default_factory=lambda: PresentationTextStyle(font_size_pt=40, bold=True, alignment=Alignment.CENTER)
    )
    closing_subtitle: PresentationTextStyle = Field(
        default_factory=lambda: PresentationTextStyle(alignment=Alignment.CENTER)
    )
    metric_value: PresentationTextStyle = Field(
        default_factory=lambda: PresentationTextStyle(
            font_size_pt=38,
            bold=True,
            alignment=Alignment.CENTER,
        )
    )
    metric_label: PresentationTextStyle = Field(
        default_factory=lambda: PresentationTextStyle(
            font_size_pt=18,
            bold=True,
            alignment=Alignment.CENTER,
        )
    )
    metric_detail: PresentationTextStyle = Field(
        default_factory=lambda: PresentationTextStyle(
            font_size_pt=15,
            alignment=Alignment.CENTER,
        )
    )
    step_label: PresentationTextStyle = Field(
        default_factory=lambda: PresentationTextStyle(font_size_pt=24, bold=True)
    )
    step_title: PresentationTextStyle = Field(
        default_factory=lambda: PresentationTextStyle(font_size_pt=19, bold=True)
    )
    step_detail: PresentationTextStyle = Field(default_factory=lambda: PresentationTextStyle(font_size_pt=16))
    quote: PresentationTextStyle = Field(
        default_factory=lambda: PresentationTextStyle(
            font_size_pt=29,
            italic=True,
            alignment=Alignment.CENTER,
        )
    )
    attribution: PresentationTextStyle = Field(
        default_factory=lambda: PresentationTextStyle(
            font_size_pt=17,
            bold=True,
            alignment=Alignment.CENTER,
        )
    )


class PresetLayout(RoleDefaultsModel):
    """Gaps in slide fractions, local boxes in fractions of a grid cell."""

    gap_x: Fraction = 0.035
    gap_y: Fraction = 0.035
    metrics_columns: int = Field(default=3, ge=1, strict=True)
    steps_columns: int = Field(default=4, ge=1, strict=True)
    media_columns: int = Field(default=2, ge=1, strict=True)
    caption_height: PositiveFraction = 0.07
    metric_value: SlideBox = Field(default_factory=lambda: SlideBox(x=0, y=0, width=1, height=0.46))
    metric_label: SlideBox = Field(default_factory=lambda: SlideBox(x=0, y=0.47, width=1, height=0.18))
    metric_detail: SlideBox = Field(default_factory=lambda: SlideBox(x=0, y=0.65, width=1, height=0.35))
    step_label: SlideBox = Field(default_factory=lambda: SlideBox(x=0, y=0, width=1, height=0.32))
    step_rule: SlideBox = Field(default_factory=lambda: SlideBox(x=0, y=0.35, width=1, height=0.012))
    step_title: SlideBox = Field(default_factory=lambda: SlideBox(x=0, y=0.39, width=1, height=0.19))
    step_detail: SlideBox = Field(default_factory=lambda: SlideBox(x=0, y=0.58, width=1, height=0.42))
    quote: SlideBox = Field(default_factory=lambda: SlideBox(x=0.055, y=0.05, width=0.89, height=0.55))
    attribution: SlideBox = Field(default_factory=lambda: SlideBox(x=0.055, y=0.66, width=0.89, height=0.28))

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
    title: SlideBox = Field(default_factory=lambda: SlideBox(x=0.06, y=0.047, width=0.88, height=0.107))
    subtitle: SlideBox = Field(default_factory=lambda: SlideBox(x=0.075, y=0.18, width=0.85, height=0.067))
    content: SlideBox = Field(default_factory=lambda: SlideBox(x=0.075, y=0.20, width=0.85, height=0.64))
    content_with_subtitle: SlideBox = Field(
        default_factory=lambda: SlideBox(x=0.075, y=0.28, width=0.85, height=0.56)
    )
    caption: SlideBox = Field(default_factory=lambda: SlideBox(x=0.075, y=0.86, width=0.85, height=0.06))
    cover_title: SlideBox = Field(default_factory=lambda: SlideBox(x=0.075, y=0.20, width=0.85, height=0.20))
    cover_details: SlideBox = Field(
        default_factory=lambda: SlideBox(x=0.1125, y=0.453, width=0.775, height=0.267)
    )
    closing_title: SlideBox = Field(
        default_factory=lambda: SlideBox(x=0.075, y=0.32, width=0.85, height=0.16)
    )
    closing_subtitle: SlideBox = Field(
        default_factory=lambda: SlideBox(x=0.075, y=0.533, width=0.85, height=0.107)
    )
    column_gap: Fraction = 0.04
    column_title_height: PositiveFraction = 0.067
    column_title_gap: Fraction = 0.02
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


class PresentationStyleProfile(StrictModel):
    kind: Literal["presentation_style"]
    slide_width_inches: Annotated[PositiveNumber, Field(ge=1, le=56)] = 13.333
    slide_height_inches: Annotated[PositiveNumber, Field(ge=1, le=56)] = 7.5
    font_name: FontName = "Arial"
    background_color: HexColor = "#FFFFFF"
    text_color: HexColor = "#374151"
    title_color: HexColor = "#1F2937"
    accent_color: HexColor = "#096E70"
    table_header_fill_color: HexColor = "#E5E7EB"
    table_cell_fill_color: HexColor = "#FFFFFF"
    text_margin_inches: NonNegativeNumber = 0.05
    bullet: str = Field(default="•", min_length=1, max_length=1)
    styles: PresentationTextStyles = Field(default_factory=PresentationTextStyles)
    layout: PresentationLayout = Field(default_factory=PresentationLayout)

    def color(self, role: str) -> str:
        override = getattr(self.styles, role).color
        if override:
            return override
        if role in {"metric_value", "step_label", "attribution"}:
            return self.accent_color
        if role in {"title", "column_title", "cover_title", "closing_title", "step_title", "metric_label"}:
            return self.title_color
        return self.text_color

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
