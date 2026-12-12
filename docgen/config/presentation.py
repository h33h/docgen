"""Typed slide and composition contracts. Office imports stay in the renderer."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, FiniteFloat, PrivateAttr, StrictInt, model_validator

from docgen.components import extend

from .common import StrictModel
from .native_charts import NATIVE_CHARTS
from .presentation_style import PresentationStyleProfile, SlideBox
from .project import ProjectBase
from .resources import ResourcesConfig

Name = Annotated[str, Field(min_length=1)]
Placeholder = Annotated[int, Field(ge=0, strict=True)] | Name


class Slide(StrictModel):
    notes: str | None = None
    # PowerPoint's advTm is an unsigned 32-bit count of milliseconds.
    duration_seconds: int | None = Field(default=None, gt=0, le=4_294_967, strict=True)
    template_layout: Name | None = None
    template_bindings: dict[Name, Placeholder] = Field(default_factory=dict)
    _bindings: dict[str, tuple[int, SlideBox]] = PrivateAttr(default_factory=dict)

    @model_validator(mode="after")
    def bindings_have_layout(self):
        if self.template_bindings and not self.template_layout:
            raise ValueError("template_bindings requires template_layout")
        return self


class TitleSlide(Slide):
    type: Literal["title"]
    title: str | None = None
    subtitle: str | None = None
    lines: list[str] = Field(default_factory=list)


class TextSlide(Slide):
    type: Literal["text"]
    title: str
    text: str | None = None
    source: Name | None = None
    subtitle: str | None = None

    @model_validator(mode="after")
    def check_content(self):
        if (self.text is None) == (self.source is None):
            raise ValueError("text slide requires exactly one of text or source")
        return self


class BulletsSlide(Slide):
    type: Literal["bullets"]
    title: str
    items: list[str] | None = Field(default=None, min_length=1)
    source: Name | None = None
    subtitle: str | None = None

    @model_validator(mode="after")
    def check_content(self):
        if (self.items is None) == (self.source is None):
            raise ValueError("bullets slide requires exactly one of items or source")
        return self


class ContentsSlide(Slide):
    type: Literal["contents"]
    title: str = "Contents"
    items: list[str] = Field(min_length=1)


class TwoColumnSlide(Slide):
    type: Literal["two_column"]
    title: str
    left: list[str] = Field(min_length=1)
    right: list[str] = Field(min_length=1)
    left_title: str | None = None
    right_title: str | None = None


class TableSlide(Slide):
    type: Literal["table"]
    title: str | None = None
    ref: str


class FigureSlide(Slide):
    type: Literal["figure"]
    title: str | None = None
    ref: str
    caption: str | None = None


class ChartSlide(Slide):
    type: Literal["chart"]
    title: str | None = None
    ref: str
    caption: str | None = None


class SourcesSlide(Slide):
    type: Literal["sources"]
    title: str = "Sources"
    items: list[str] = Field(min_length=1)


class ThanksSlide(Slide):
    type: Literal["thanks"]
    title: str = "Thank you"
    subtitle: str | None = None


class LinkedSlide(Slide):
    type: Literal["linked"]
    source: Name
    title: str | None = None


class OutlineSlide(Slide):
    type: Literal["outline"]
    roles: list[Name] | None = Field(default=None, min_length=1)


class Component(StrictModel):
    slot: Name


class TextComponent(Component):
    type: Literal["text"]
    text: str
    role: Literal["body", "subtitle", "column_title", "caption"] = "body"


class BulletsComponent(Component):
    type: Literal["bullets"]
    items: list[str] = Field(min_length=1)


class TableComponent(Component):
    type: Literal["table"]
    ref: str


class FigureComponent(Component):
    type: Literal["figure"]
    ref: str


class ChartComponent(Component):
    type: Literal["chart"]
    ref: str


class Metric(StrictModel):
    value: Name | StrictInt | Annotated[FiniteFloat, Field(strict=True)]
    label: Name
    detail: Name | None = None


class Step(StrictModel):
    title: Name
    detail: Name | None = None


class Milestone(Step):
    label: Name


class Quote(StrictModel):
    text: Name
    attribution: Name | None = None


class Panel(StrictModel):
    ref: Name
    caption: str | None = None


class ChartPanel(Panel):
    native: bool = True


class GridSlide(Slide):
    title: str | None = None
    columns: int | None = Field(default=None, ge=1, strict=True)


class MetricsSlide(GridSlide):
    type: Literal["metrics"]
    items: list[Metric] = Field(min_length=1)


class StepsSlide(GridSlide):
    type: Literal["steps"]
    items: list[Step] = Field(min_length=1)


class TimelineSlide(GridSlide):
    type: Literal["timeline"]
    items: list[Milestone] = Field(min_length=1)


class GallerySlide(GridSlide):
    type: Literal["gallery"]
    items: list[Panel] = Field(min_length=1)


class ChartsSlide(GridSlide):
    type: Literal["charts"]
    items: list[ChartPanel] = Field(min_length=1)


class QuoteSlide(Slide, Quote):
    type: Literal["quote"]
    title: str | None = None


class MetricComponent(Component, Metric):
    type: Literal["metric"]


class StepComponent(Component, Milestone):
    type: Literal["step"]


class QuoteComponent(Component, Quote):
    type: Literal["quote"]


SlideComponent = Annotated[
    TextComponent
    | BulletsComponent
    | TableComponent
    | FigureComponent
    | ChartComponent
    | MetricComponent
    | StepComponent
    | QuoteComponent,
    Field(discriminator="type"),
]


class CompositionSlide(Slide):
    type: Literal["composition"]
    title: str | None = None
    layout: Name = "two-columns"
    components: list[SlideComponent] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_slots(self):
        if len({c.slot for c in self.components}) != len(self.components):
            raise ValueError("duplicate slot in composition")
        return self


PresentationSlide = Annotated[
    TitleSlide
    | TextSlide
    | BulletsSlide
    | ContentsSlide
    | TwoColumnSlide
    | TableSlide
    | FigureSlide
    | ChartSlide
    | SourcesSlide
    | ThanksSlide
    | CompositionSlide
    | MetricsSlide
    | StepsSlide
    | TimelineSlide
    | GallerySlide
    | ChartsSlide
    | QuoteSlide
    | LinkedSlide
    | OutlineSlide,
    Field(discriminator="type"),
]
PresentationSlide = extend("slide", Slide, PresentationSlide)


class PresentationConfig(ProjectBase):
    kind: Literal["presentation"]
    title: str
    subtitle: str | None = None
    author: str | None = None
    source_document: Path | None = None
    style_profile: PresentationStyleProfile | Path = Field(
        default_factory=lambda: PresentationStyleProfile(kind="presentation_style")
    )
    output: Path = Path("presentation.pptx")
    resources: ResourcesConfig = Field(default_factory=ResourcesConfig)
    slides: list[PresentationSlide] = Field(min_length=1)

    @model_validator(mode="after")
    def presentation_graph_is_consistent(self):
        if self.output.suffix.lower() != ".pptx":
            raise ValueError("presentation output must use .pptx extension")
        table_ids = {table.id for table in self.resources.tables}
        figures = {figure.id: figure for figure in self.resources.figures}
        for index, slide in enumerate(self.slides):
            if isinstance(slide, CompositionSlide) and isinstance(
                self.style_profile, PresentationStyleProfile
            ):
                slots = self.style_profile.layout.slots(slide.layout)
                for component in slide.components:
                    if component.slot not in slots:
                        raise ValueError(f"slides.{index}: unknown slot {component.slot!r} in {slide.layout}")
            elements = slide.components if isinstance(slide, CompositionSlide) else [slide]
            if isinstance(slide, (GallerySlide, ChartsSlide)):
                elements = slide.items
            for item in elements:
                if isinstance(item, (TableSlide, TableComponent)) and item.ref not in table_ids:
                    raise ValueError(f"slides.{index}: unknown table resource: {item.ref}")
                if isinstance(item, (FigureSlide, FigureComponent, ChartSlide, ChartComponent, Panel)):
                    if item.ref not in figures:
                        raise ValueError(f"slides.{index}: unknown figure resource: {item.ref}")
                    native = isinstance(item, (ChartSlide, ChartComponent)) or (
                        isinstance(item, ChartPanel) and item.native
                    )
                    if native and figures[item.ref].type not in NATIVE_CHARTS:
                        raise ValueError(f"slides.{index}: unsupported native chart resource: {item.ref}")
                    if isinstance(item, ChartPanel) and figures[item.ref].type == "image":
                        raise ValueError(f"slides.{index}: expected chart resource: {item.ref}")
            if isinstance(slide, (GridSlide, QuoteSlide, CompositionSlide)) and isinstance(
                self.style_profile, PresentationStyleProfile
            ):
                from .presentation_layout import validate_regions

                validate_regions(self, slide, index)
        return self


def resolve_slides(config: PresentationConfig, blocks: list[dict], *, charts_only=False) -> PresentationConfig:
    """Finish cross-file validation once styles, template and document data are resolved."""
    from .presentation_links import project_slides

    slides = project_slides(config.slides, blocks)
    resolved = PresentationConfig.model_validate({**dict(config), "slides": slides})
    if not charts_only and (config.base_template is not None or any(s.template_layout for s in slides)):
        from docgen.presentation.template import validate_template

        return validate_template(resolved)
    return resolved


def presentation_warnings(config: PresentationConfig) -> list[tuple[str, str]]:
    from .presentation_checks import layout_warnings

    return list(layout_warnings(config))
