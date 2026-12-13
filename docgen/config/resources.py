"""Shared resource contracts for DOCX, PPTX and standalone charts."""

from math import isfinite, ulp
from pathlib import Path
from typing import Annotated, Literal

from docgen.components import extend
from pydantic import (
    Discriminator,
    Field,
    FiniteFloat,
    PositiveInt,
    StrictInt,
    Tag,
    model_validator,
)

from .common import StrictModel
from .data import ChartStyle, Color, Column, Key, Precision
from .math import MathFormat, validate_inline_syntax
from .style_common import PositiveNumber


class TableMerge(StrictModel):
    """Zero-based top-left corner, counting the optional header as row zero."""

    row: int = Field(ge=0)
    column: int = Field(ge=0)
    row_span: PositiveInt = 1
    column_span: PositiveInt = 1


class TableResource(StrictModel):
    id: str
    headers: list[str] | None = None
    rows: list[list[str]] = Field(min_length=1)
    column_widths_cm: list[PositiveNumber] | None = None
    merges: list[TableMerge] = Field(default_factory=list)
    caption: str | None = None
    markup: Literal["markdown"] | None = None
    math: MathFormat | None = None

    @model_validator(mode="after")
    def rows_have_consistent_width(self):
        widths = {len(row) for row in self.rows}
        if self.headers is not None:
            widths.add(len(self.headers))
        if len(widths) != 1 or 0 in widths:
            raise ValueError("table rows and headers must have the same width")
        column_count = next(iter(widths))
        if self.column_widths_cm is not None and len(self.column_widths_cm) != column_count:
            raise ValueError("column_widths_cm must match table width")
        if self.merges:
            self._validate_merges(column_count)
        cells = [*(self.headers or []), *(cell for row in self.rows for cell in row)]
        for cell in cells:
            validate_inline_syntax(cell, self.markup, self.math)
        return self

    def _validate_merges(self, width: int) -> None:
        rows = [self.headers, *self.rows] if self.headers else self.rows
        covered = set()
        for merge in self.merges:
            end_row = merge.row + merge.row_span
            end_column = merge.column + merge.column_span
            if merge.row_span == merge.column_span == 1:
                raise ValueError("a merge must span multiple cells")
            if end_row > len(rows) or end_column > width:
                raise ValueError("merge outside table bounds")
            if self.headers and merge.row == 0 and merge.row_span > 1:
                raise ValueError("cannot merge header and body rows")
            for r in range(merge.row, end_row):
                for c in range(merge.column, end_column):
                    if (r, c) in covered:
                        raise ValueError(f"overlapping table merges at row {r}, column {c}")
                    if (r, c) != (merge.row, merge.column) and rows[r][c]:
                        raise ValueError(f"merged cell at row {r}, column {c} must be empty")
                    covered.add((r, c))


def _require_finite_span(values: list[float] | tuple[float, ...], message: str = "chart range must be finite"):
    if values and not isfinite(max(values) - min(values)):
        raise ValueError(message)


NonNegativeFiniteFloat = Annotated[FiniteFloat, Field(ge=0)]
ErrorValues = Annotated[list[NonNegativeFiniteFloat], Field(min_length=1)]
AxisScale = Literal["linear", "log"]
Numbers = Annotated[list[FiniteFloat], Field(min_length=1)]
Labels = Annotated[list[str], Field(min_length=1)]
AnnotationX = (
    StrictInt
    | Annotated[float, Field(strict=True, allow_inf_nan=False)]
    | Annotated[str, Field(min_length=1)]
)


class ReferenceLine(StrictModel):
    axis: Literal["x", "y"] = "y"
    value: FiniteFloat
    label: str | None = None
    color: Color | None = None
    style: Literal["solid", "dashed", "dotted", "dashdot"] = "dashed"
    width: PositiveNumber = 1.2


class ChartAnnotation(StrictModel):
    x: AnnotationX
    y: FiniteFloat
    text: str = Field(min_length=1)
    dx: FiniteFloat = 0
    dy: FiniteFloat = 14
    color: Color | None = None
    arrow: bool = True


class ChartBand(StrictModel):
    lower: Numbers
    upper: Numbers
    label: str | None = None
    color: Color | None = None
    alpha: Annotated[FiniteFloat, Field(gt=0, le=1)] = 0.2
    series: Column | None = None

    @model_validator(mode="after")
    def valid_band(self):
        if len(self.lower) != len(self.upper):
            raise ValueError("band lower and upper must have equal length")
        if any(lo > hi for lo, hi in zip(self.lower, self.upper)):
            raise ValueError("band lower values must not exceed upper values")
        _require_finite_span([*self.lower, *self.upper])
        return self


class ChartOptions(ChartStyle):
    show_values: bool = True
    grid: bool = False
    xlabel: str | None = None
    ylabel: str | None = None
    xlim: tuple[FiniteFloat, FiniteFloat] | None = None
    ylim: tuple[FiniteFloat, FiniteFloat] | None = None
    xscale: AxisScale = "linear"
    yscale: AxisScale = "linear"
    xtick_rotation: Annotated[FiniteFloat, Field(ge=-90, le=90)] = 0
    value_decimals: Precision | None = None
    value_suffix: str = ""
    reference_lines: list[ReferenceLine] = Field(default_factory=list)
    error_bars: ErrorValues | dict[Column, ErrorValues] | None = None
    annotations: list[ChartAnnotation] = Field(default_factory=list)
    bands: list[ChartBand] | dict[Column, ChartBand] = Field(default_factory=list)

    @model_validator(mode="after")
    def limits_increase(self):
        for axis_name, bounds, scale in (
            ("xlim", self.xlim, self.xscale),
            ("ylim", self.ylim, self.yscale),
        ):
            if bounds:
                if bounds[0] >= bounds[1]:
                    raise ValueError("axis limits must increase")
                if not isfinite(bounds[1] - bounds[0]):
                    raise ValueError("axis limit range must be finite")
                if scale == "log" and bounds[0] <= 0:
                    raise ValueError(f"log scale requires strictly positive {axis_name}")
        for ref_line in self.reference_lines:
            if ref_line.axis == "x" and self.xscale == "log" and ref_line.value <= 0:
                raise ValueError("log xscale requires strictly positive x reference line")
            if ref_line.axis == "y" and self.yscale == "log" and ref_line.value <= 0:
                raise ValueError("log yscale requires strictly positive y reference line")
        return self


def _validate_chart_options(
    chart_type: str,
    options: ChartOptions,
    *,
    x_kind: Literal["numeric", "category", "polar"],
    y_kind: Literal["numeric", "category", "polar", "counts"],
    x_values: list[float] | tuple[float, ...] = (),
    y_values: list[float] | tuple[float, ...] = (),
    labels: list[str] | None = None,
    series_names: set[str] | None = None,
) -> None:
    if options.xscale == "log":
        if x_kind != "numeric":
            raise ValueError(f"xscale='log' is not supported for {chart_type}")
        if any(v <= 0 for v in x_values):
            raise ValueError(f"log xscale requires strictly positive values for {chart_type}")
    if options.yscale == "log":
        if y_kind not in {"numeric", "counts"}:
            raise ValueError(f"yscale='log' is not supported for {chart_type}")
        if y_kind == "numeric" and any(v <= 0 for v in y_values):
            raise ValueError(f"log yscale requires strictly positive values for {chart_type}")
    if options.bands:
        if chart_type == "line":
            if not isinstance(options.bands, list):
                raise ValueError("line bands must be a list of bands")
            for band in options.bands:
                if band.series is not None:
                    raise ValueError("band.series is only supported for multi_line")
                if labels is not None and len(band.lower) != len(labels):
                    raise ValueError("band length must match labels length")
                if options.yscale == "log" and any(v <= 0 for v in (*band.lower, *band.upper)):
                    raise ValueError("log yscale requires strictly positive band bounds")
        elif chart_type == "multi_line":
            items = list(options.bands.items()) if isinstance(options.bands, dict) else [(b.series, b) for b in options.bands]
            for key, band in items:
                if key is not None and series_names is not None and key not in series_names:
                    raise ValueError(f"band references unknown series {key!r}")
                if labels is not None and len(band.lower) != len(labels):
                    raise ValueError("band length must match labels length")
                if options.yscale == "log" and any(v <= 0 for v in (*band.lower, *band.upper)):
                    raise ValueError("log yscale requires strictly positive band bounds")
        else:
            raise ValueError(f"bands is only supported for line and multi_line, not {chart_type}")
    for ann in options.annotations:
        if x_kind == "category" and labels is not None:
            if isinstance(ann.x, str):
                if ann.x not in labels:
                    raise ValueError(f"annotation references unknown category label {ann.x!r}")
            elif ann.x < -0.5 or ann.x > len(labels) - 0.5:
                raise ValueError(f"annotation x={ann.x} is outside category index range")
        elif x_kind == "numeric":
            if isinstance(ann.x, str):
                raise ValueError(f"annotation x must be numeric for {chart_type}")
            if options.xscale == "log" and ann.x <= 0:
                raise ValueError("annotation x must be positive for log xscale")
        elif x_kind == "polar":
            raise ValueError(f"annotations are not supported for {chart_type}")
        if y_kind in {"numeric", "counts"} and options.yscale == "log" and ann.y <= 0:
            raise ValueError("annotation y must be positive for log yscale")


class MultiSeriesOptions(ChartOptions):
    legend: Literal["best", "upper left", "upper right", "lower left", "lower right", "off"] = "best"


class RadarOptions(MultiSeriesOptions):
    fill_alpha: Annotated[FiniteFloat, Field(ge=0, le=1)] = 0.2


class ComboOptions(MultiSeriesOptions):
    secondary_ylabel: str | None = None
    secondary_ylim: tuple[FiniteFloat, FiniteFloat] | None = None
    secondary_axis: bool = False

    @model_validator(mode="after")
    def secondary_limits_increase(self):
        if self.secondary_ylim:
            if self.secondary_ylim[0] >= self.secondary_ylim[1]:
                raise ValueError("secondary_ylim axis limits must increase")
            if not isfinite(self.secondary_ylim[1] - self.secondary_ylim[0]):
                raise ValueError("secondary_ylim range must be finite")
        return self


class PieOptions(ChartStyle):
    show_percentages: bool = True
    start_angle: FiniteFloat = 90
    minimum_label_percent: float = Field(default=3, ge=0, le=100)


class ImageFigure(StrictModel):
    id: str
    type: Literal["image"]
    path: Path
    caption: str | None = None
    width_inches: PositiveNumber | None = None


class CategoryFigure(StrictModel):
    id: str
    labels: list[str] = Field(min_length=1)
    values: list[FiniteFloat] = Field(min_length=1)
    caption: str | None = None
    title: str | None = None
    colors: list[Color] | None = None
    width_inches: PositiveNumber | None = None

    @model_validator(mode="after")
    def category_lengths_match(self):
        if len(self.labels) != len(self.values):
            raise ValueError("figure labels and values must have equal length")
        if self.colors is not None and len(self.colors) != len(self.labels):
            raise ValueError("figure colors must match labels")
        _require_finite_span(self.values)
        return self


class BarFigure(CategoryFigure):
    type: Literal["bar"]
    options: ChartOptions = Field(default_factory=ChartOptions)

    @model_validator(mode="after")
    def valid_error_bars(self):
        if self.options.error_bars is not None:
            if not isinstance(self.options.error_bars, list) or len(self.options.error_bars) != len(self.values):
                raise ValueError("bar error_bars must be a list matching values length")
            if self.options.yscale == "log" and any(v - e <= 0 for v, e in zip(self.values, self.options.error_bars)):
                raise ValueError("log yscale requires strictly positive lower error bar bounds")
        _validate_chart_options(
            self.type, self.options, x_kind="category", y_kind="numeric", y_values=self.values, labels=self.labels
        )
        return self


class HorizontalBarFigure(CategoryFigure):
    type: Literal["horizontal_bar"]
    options: ChartOptions = Field(default_factory=ChartOptions)

    @model_validator(mode="after")
    def valid_error_bars(self):
        if self.options.error_bars is not None:
            if not isinstance(self.options.error_bars, list) or len(self.options.error_bars) != len(self.values):
                raise ValueError("horizontal_bar error_bars must be a list matching values length")
            if self.options.xscale == "log" and any(v - e <= 0 for v, e in zip(self.values, self.options.error_bars)):
                raise ValueError("log xscale requires strictly positive lower error bar bounds")
        _validate_chart_options(
            self.type, self.options, x_kind="numeric", y_kind="category", x_values=self.values, labels=self.labels
        )
        return self


class LineFigure(CategoryFigure):
    type: Literal["line"]
    options: ChartOptions = Field(default_factory=ChartOptions)

    @model_validator(mode="after")
    def valid_error_bars(self):
        if self.options.error_bars is not None:
            if not isinstance(self.options.error_bars, list) or len(self.options.error_bars) != len(self.values):
                raise ValueError("line error_bars must be a list matching values length")
            if self.options.yscale == "log" and any(v - e <= 0 for v, e in zip(self.values, self.options.error_bars)):
                raise ValueError("log yscale requires strictly positive lower error bar bounds")
        _validate_chart_options(
            self.type, self.options, x_kind="category", y_kind="numeric", y_values=self.values, labels=self.labels
        )
        return self


class AnalysisFigure(CategoryFigure):
    type: Literal["area", "waterfall", "pareto"]
    options: ChartOptions = Field(default_factory=ChartOptions)

    @model_validator(mode="after")
    def valid_totals(self):
        from itertools import accumulate
        from math import isfinite

        if self.options.error_bars is not None:
            raise ValueError(f"error_bars is not supported for {self.type}")
        if self.type == "pareto" and (min(self.values) < 0 or max(self.values) == 0):
            raise ValueError("Pareto values must be nonnegative with a positive total")
        if self.type == "waterfall" and not all(map(isfinite, accumulate(self.values))):
            raise ValueError("waterfall subtotals must be finite")
        if not isfinite(max(self.values) - min(self.values)):
            raise ValueError("chart range must be finite")
        if self.type == "area" and len(self.values) < 2:
            raise ValueError("an area chart requires at least two samples")
        y_kind = "category" if self.type == "waterfall" else "numeric"
        _validate_chart_options(
            self.type, self.options, x_kind="category", y_kind=y_kind, y_values=self.values, labels=self.labels
        )
        return self


class PieFigure(CategoryFigure):
    type: Literal["pie", "donut"]
    options: PieOptions = Field(default_factory=PieOptions)

    @model_validator(mode="after")
    def values_form_a_distribution(self):
        if any(value < 0 for value in self.values) or not any(value > 0 for value in self.values):
            raise ValueError("pie values must be nonnegative with a positive total")
        return self


class ChartBase(StrictModel):
    id: str
    caption: str | None = None
    title: str | None = None
    width_inches: PositiveNumber | None = None
    options: ChartOptions = Field(default_factory=ChartOptions)


class MultiSeriesFigure(ChartBase):
    type: Literal["grouped_bar", "stacked_bar", "stacked_horizontal_bar", "stacked_bar_100", "multi_line"]
    options: MultiSeriesOptions = Field(default_factory=MultiSeriesOptions)
    labels: Labels
    series: dict[Column, Numbers] = Field(min_length=1)
    colors: list[Color] | None = None

    @model_validator(mode="after")
    def series_lengths_match(self):
        if any(len(values) != len(self.labels) for values in self.series.values()):
            raise ValueError("each series must match labels")
        if self.colors is not None and len(self.colors) != len(self.series):
            raise ValueError("figure colors must match series")
        all_values = [value for values in self.series.values() for value in values]
        _require_finite_span(all_values)
        is_stacked = self.type in {"stacked_bar", "stacked_horizontal_bar", "stacked_bar_100"}
        if self.options.error_bars is not None:
            if is_stacked:
                raise ValueError(f"error_bars is not supported for {self.type}")
            if not isinstance(self.options.error_bars, dict):
                raise ValueError(f"{self.type} error_bars must map series names to error lists")
            for key, errs in self.options.error_bars.items():
                if key not in self.series:
                    raise ValueError(f"error_bars references unknown series {key!r}")
                if len(errs) != len(self.labels):
                    raise ValueError(f"error_bars for {key!r} must match labels length")
        if self.type == "stacked_bar_100":
            if any(value < 0 for value in all_values):
                raise ValueError("stacked_bar_100 values must be nonnegative")
            totals = [0.0] * len(self.labels)
            for values in self.series.values():
                for index, value in enumerate(values):
                    totals[index] += value
                    if not isfinite(totals[index]):
                        raise ValueError("stacked_bar_100 totals must be finite")
            if any(total <= 0 for total in totals):
                raise ValueError("stacked_bar_100 category totals must be strictly positive")
        elif self.type in {"stacked_bar", "stacked_horizontal_bar"}:
            pos = [0.0] * len(self.labels)
            neg = [0.0] * len(self.labels)
            for values in self.series.values():
                for index, value in enumerate(values):
                    if value >= 0:
                        pos[index] += value
                        if not isfinite(pos[index]):
                            raise ValueError("stacked bar totals must be finite")
                    else:
                        neg[index] += value
                        if not isfinite(neg[index]):
                            raise ValueError("stacked bar totals must be finite")
            _require_finite_span([*pos, *neg])
        if self.type == "stacked_bar_100" and self.options.yscale == "log":
            raise ValueError("yscale='log' is not supported for stacked_bar_100")
        if self.options.error_bars is not None and isinstance(self.options.error_bars, dict):
            if self.options.yscale == "log":
                for key, errs in self.options.error_bars.items():
                    if any(v - e <= 0 for v, e in zip(self.series[key], errs)):
                        raise ValueError(f"log yscale requires strictly positive lower error bar bounds for {key!r}")
        if self.type == "stacked_horizontal_bar":
            _validate_chart_options(
                self.type,
                self.options,
                x_kind="numeric",
                y_kind="category",
                x_values=all_values,
                labels=self.labels,
                series_names=set(self.series),
            )
        else:
            _validate_chart_options(
                self.type,
                self.options,
                x_kind="category",
                y_kind="numeric",
                y_values=all_values,
                labels=self.labels,
                series_names=set(self.series),
            )
        return self


class ComboFigure(ChartBase):
    type: Literal["combo"]
    options: ComboOptions = Field(default_factory=ComboOptions)
    labels: Labels
    bars: Numbers | dict[Column, Numbers]
    line: Numbers | dict[Column, Numbers]
    bar_label: str | None = None
    line_label: str | None = None
    colors: list[Color] | None = None

    def bar_series(self) -> dict[str, list[float]]:
        if isinstance(self.bars, dict):
            return dict(self.bars)
        return {self.bar_label or self.options.ylabel or "Bars": list(self.bars)}

    def line_series(self) -> dict[str, list[float]]:
        if isinstance(self.line, dict):
            return dict(self.line)
        return {self.line_label or self.options.secondary_ylabel or "Line": list(self.line)}

    @model_validator(mode="after")
    def combo_lengths_match(self):
        if isinstance(self.bars, dict) and not self.bars:
            raise ValueError("combo bars must not be empty")
        if isinstance(self.line, dict) and not self.line:
            raise ValueError("combo line must not be empty")
        bars = self.bar_series()
        lines = self.line_series()
        for values in (*bars.values(), *lines.values()):
            if len(values) != len(self.labels):
                raise ValueError("combo bars and line must match labels length")
        if self.options.error_bars is not None:
            if isinstance(self.options.error_bars, list):
                if isinstance(self.bars, dict) or len(self.options.error_bars) != len(self.labels):
                    raise ValueError("combo list error_bars requires single bar series matching labels length")
            else:
                known_series = set(bars) | set(lines)
                for key, errs in self.options.error_bars.items():
                    if key not in known_series:
                        raise ValueError(f"error_bars references unknown series {key!r}")
                    if len(errs) != len(self.labels):
                        raise ValueError(f"error_bars for {key!r} must match labels length")
        bar_vals = [v for values in bars.values() for v in values]
        line_vals = [v for values in lines.values() for v in values]
        _require_finite_span(bar_vals)
        _require_finite_span(line_vals)
        total_series = len(bars) + len(lines)
        if self.colors is not None and len(self.colors) != total_series:
            raise ValueError("combo colors must match total bar and line series count")
        use_secondary = bool(
            self.options.secondary_axis
            or self.options.secondary_ylabel is not None
            or self.options.secondary_ylim is not None
        )
        if self.options.error_bars is not None and self.options.yscale == "log":
            if isinstance(self.options.error_bars, list):
                first_bars = next(iter(bars.values()))
                if any(v - e <= 0 for v, e in zip(first_bars, self.options.error_bars)):
                    raise ValueError("log yscale requires strictly positive lower error bar bounds")
            else:
                for key, errs in self.options.error_bars.items():
                    if key in bars or (not use_secondary and key in lines):
                        vals = bars[key] if key in bars else lines[key]
                        if any(v - e <= 0 for v, e in zip(vals, errs)):
                            raise ValueError(f"log yscale requires strictly positive lower error bar bounds for {key!r}")
        y_vals = bar_vals if use_secondary else [*bar_vals, *line_vals]
        _validate_chart_options(
            self.type, self.options, x_kind="category", y_kind="numeric", y_values=y_vals, labels=self.labels
        )
        return self


class ScatterFigure(ChartBase):
    type: Literal["scatter"]
    x: Numbers
    y: Numbers

    @model_validator(mode="after")
    def axes_match(self):
        if self.options.error_bars is not None:
            raise ValueError("error_bars is not supported for scatter")
        if len(self.x) != len(self.y):
            raise ValueError("scatter x and y must have equal length")
        _require_finite_span(self.x)
        _require_finite_span(self.y)
        _validate_chart_options(
            self.type, self.options, x_kind="numeric", y_kind="numeric", x_values=self.x, y_values=self.y
        )
        return self


class ScatterSeries(StrictModel):
    x: Numbers
    y: Numbers

    @model_validator(mode="after")
    def axes_match(self):
        if len(self.x) != len(self.y):
            raise ValueError("scatter series x and y must have equal length")
        _require_finite_span(self.x)
        _require_finite_span(self.y)
        return self


class MultiScatterFigure(ChartBase):
    type: Literal["multi_scatter"]
    options: MultiSeriesOptions = Field(default_factory=MultiSeriesOptions)
    series: dict[Column, ScatterSeries] = Field(min_length=1)
    colors: list[Color] | None = None
    trendline: bool = False

    @model_validator(mode="after")
    def valid_multi_scatter(self):
        if self.options.error_bars is not None:
            raise ValueError("error_bars is not supported for multi_scatter")
        if self.colors is not None and len(self.colors) != len(self.series):
            raise ValueError("figure colors must match series")
        all_x = [v for s in self.series.values() for v in s.x]
        all_y = [v for s in self.series.values() for v in s.y]
        _require_finite_span(all_x)
        _require_finite_span(all_y)
        if self.trendline:
            for name, s in self.series.items():
                if len(s.x) < 2 or min(s.x) == max(s.x):
                    raise ValueError(f"trendline requires at least two distinct x values in series {name!r}")
        _validate_chart_options(
            self.type, self.options, x_kind="numeric", y_kind="numeric", x_values=all_x, y_values=all_y
        )
        return self


class RadarFigure(ChartBase):
    type: Literal["radar"]
    options: RadarOptions = Field(default_factory=RadarOptions)
    labels: Annotated[list[str], Field(min_length=3)]
    values: Numbers | None = None
    series: dict[Column, Numbers] | None = Field(default=None, min_length=1)
    colors: list[Color] | None = None

    def resolved_series(self) -> dict[str, list[float]]:
        if self.series is not None:
            return {name: list(vals) for name, vals in self.series.items()}
        assert self.values is not None
        return {self.title or self.id: list(self.values)}

    @model_validator(mode="after")
    def valid_radar(self):
        if (self.values is None) == (self.series is None):
            raise ValueError("radar requires exactly one of values or series")
        if self.options.error_bars is not None:
            raise ValueError("error_bars is not supported for radar")
        series_map = self.resolved_series()
        for vals in series_map.values():
            if len(vals) != len(self.labels):
                raise ValueError("radar values must match labels length")
        if self.colors is not None and len(self.colors) != len(series_map):
            raise ValueError("radar colors must match series count")
        all_vals = [v for vals in series_map.values() for v in vals]
        _require_finite_span(all_vals)
        _validate_chart_options(self.type, self.options, x_kind="polar", y_kind="polar")
        return self


class HistogramFigure(ChartBase):
    type: Literal["histogram"]
    values: Numbers
    bins: PositiveInt = Field(default=10, le=10000)

    @model_validator(mode="after")
    def valid_histogram_range(self):
        if self.options.error_bars is not None:
            raise ValueError("error_bars is not supported for histogram")
        lo, hi = min(self.values), max(self.values)
        span = hi - lo
        if not isfinite(span):
            raise ValueError("chart range must be finite")
        edge_lo, edge_hi = (lo - 0.5, hi + 0.5) if span == 0 else (lo, hi)
        effective_span = edge_hi - edge_lo
        if not isfinite(effective_span) or effective_span <= 0 or effective_span / self.bins <= ulp(max(abs(edge_lo), abs(edge_hi))):
            raise ValueError("too many bins for histogram data range")
        _validate_chart_options(
            self.type, self.options, x_kind="numeric", y_kind="counts", x_values=self.values
        )
        return self


class BoxPlotFigure(ChartBase):
    type: Literal["boxplot"]
    series: dict[Column, Numbers] = Field(min_length=1)

    @model_validator(mode="after")
    def valid_boxplot_range(self):
        if self.options.error_bars is not None:
            raise ValueError("error_bars is not supported for boxplot")
        all_vals = [value for values in self.series.values() for value in values]
        _require_finite_span(all_vals)
        _validate_chart_options(
            self.type, self.options, x_kind="category", y_kind="numeric", y_values=all_vals, labels=list(self.series)
        )
        return self


class HeatmapFigure(ChartBase):
    type: Literal["heatmap"]
    columns: Labels
    rows: Labels
    values: list[Numbers] = Field(min_length=1)

    @model_validator(mode="after")
    def matrix_matches(self):
        if self.options.error_bars is not None:
            raise ValueError("error_bars is not supported for heatmap")
        if len(self.rows) != len(self.values) or any(len(row) != len(self.columns) for row in self.values):
            raise ValueError("heatmap dimensions must match row and column labels")
        _require_finite_span([value for row in self.values for value in row])
        _validate_chart_options(
            self.type, self.options, x_kind="category", y_kind="category", labels=self.columns
        )
        return self


class GanttFigure(ChartBase):
    type: Literal["gantt"]
    labels: Labels
    starts: Numbers
    durations: list[PositiveNumber] = Field(min_length=1)

    @model_validator(mode="after")
    def lengths_match(self):
        if self.options.error_bars is not None:
            raise ValueError("error_bars is not supported for gantt")
        if not len(self.labels) == len(self.starts) == len(self.durations):
            raise ValueError("gantt starts and durations must match labels")
        ends = [start + duration for start, duration in zip(self.starts, self.durations)]
        if not all(map(isfinite, ends)):
            raise ValueError("gantt end positions must be finite")
        _require_finite_span([*self.starts, *ends])
        _validate_chart_options(
            self.type, self.options, x_kind="numeric", y_kind="category", x_values=[*self.starts, *ends]
        )
        return self


class StructureNode(StrictModel):
    id: str
    label: str
    x: FiniteFloat | None = None
    y: FiniteFloat | None = None
    shape: Literal["rect", "circle", "diamond", "cylinder", "stadium"] = "rect"
    size: PositiveNumber | None = None
    width: PositiveNumber | None = None
    height: PositiveNumber | None = None
    color: Color = "#95a5a6"
    font_size: PositiveNumber = 10


class StructureConnection(StrictModel):
    from_id: str = Field(alias="from")
    to_id: str = Field(alias="to")
    label: str | None = None
    style: Literal["solid", "dashed", "thick"] = "solid"


class StructureGroup(StrictModel):
    id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    nodes: list[str] = Field(default_factory=list)
    parent: str | None = None


class StructureOptions(ChartStyle):
    layout: Literal["manual", "tree", "grid", "force"] = "manual"
    layout_direction: Literal["TB", "LR"] = "TB"
    node_spacing: PositiveNumber = 0.15
    level_spacing: PositiveNumber = 0.2
    grid_columns: PositiveInt | None = None
    force_iterations: PositiveInt = 50
    force_k: PositiveNumber = 0.3
    force_repulsion: PositiveNumber = 0.1
    adjust_overlaps: bool = True
    overlap_iterations: PositiveInt = 10
    minimum_padding: FiniteFloat = Field(default=0.02, ge=0)
    bounds_margin: FiniteFloat = Field(default=0.05, ge=0)


class StructureFigure(StrictModel):
    id: str
    type: Literal["structure"]
    nodes: list[StructureNode] = Field(min_length=1)
    connections: list[StructureConnection] = Field(default_factory=list)
    subgraphs: list[StructureGroup] = Field(default_factory=list)
    caption: str | None = None
    title: str | None = None
    width_inches: PositiveNumber | None = None
    options: StructureOptions = Field(default_factory=StructureOptions)

    @model_validator(mode="after")
    def graph_is_consistent(self):
        node_ids = [node.id for node in self.nodes]
        if len(node_ids) != len(set(node_ids)):
            raise ValueError("duplicate structure node id")
        known = set(node_ids)
        for connection in self.connections:
            if connection.from_id not in known or connection.to_id not in known:
                raise ValueError("connection references unknown structure node")
        group_ids = [group.id for group in self.subgraphs]
        if len(group_ids) != len(set(group_ids)):
            raise ValueError("duplicate structure subgraph id")
        known_groups = set(group_ids)
        parent_map = {group.id: group.parent for group in self.subgraphs}
        for group in self.subgraphs:
            for nid in group.nodes:
                if nid not in known:
                    raise ValueError(f"subgraph {group.id!r} references unknown structure node {nid!r}")
            if group.parent is not None:
                if group.parent not in known_groups:
                    raise ValueError(f"subgraph {group.id!r} references unknown parent {group.parent!r}")
                cur = group.parent
                seen_g = {group.id}
                while cur is not None:
                    if cur in seen_g:
                        raise ValueError("structure subgraph parent cycle")
                    seen_g.add(cur)
                    cur = parent_map.get(cur)
        if self.options.layout == "manual":
            if any(node.x is None or node.y is None for node in self.nodes):
                raise ValueError("manual structure layout requires x and y for every node")
            _require_finite_span([node.x for node in self.nodes])
            _require_finite_span([node.y for node in self.nodes])
        return self


class SequenceParticipant(StrictModel):
    id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    kind: Literal["participant", "actor"] = "participant"


class SequenceMessage(StrictModel):
    kind: Literal["message"] = "message"
    from_id: str = Field(alias="from", min_length=1)
    to_id: str = Field(alias="to", min_length=1)
    text: str = ""
    style: Literal["solid", "dashed"] = "solid"
    activate_target: bool = False
    deactivate_source: bool = False


class SequenceNote(StrictModel):
    kind: Literal["note"] = "note"
    position: Literal["left_of", "right_of", "over"]
    participants: list[str] = Field(min_length=1, max_length=2)
    text: str = Field(min_length=1)


class SequenceActivation(StrictModel):
    kind: Literal["activation"] = "activation"
    participant: str = Field(min_length=1)
    active: bool


class SequenceBranch(StrictModel):
    label: str = ""
    events: list["SequenceEvent"] = Field(min_length=1)


class SequenceBlock(StrictModel):
    kind: Literal["block"] = "block"
    operator: Literal["alt", "opt", "loop"]
    label: str = ""
    events: list["SequenceEvent"] = Field(min_length=1)
    branches: list[SequenceBranch] = Field(default_factory=list)

    @model_validator(mode="after")
    def valid_branches(self):
        if self.branches and self.operator != "alt":
            raise ValueError("else branches are only supported for alt blocks")
        return self


SequenceEvent = Annotated[
    SequenceMessage | SequenceNote | SequenceActivation | SequenceBlock,
    Field(discriminator="kind"),
]
SequenceBranch.model_rebuild()
SequenceBlock.model_rebuild()


class SequenceFigure(StrictModel):
    id: str
    type: Literal["sequence"]
    participants: list[SequenceParticipant] = Field(min_length=1)
    events: list[SequenceEvent] = Field(min_length=1)
    caption: str | None = None
    title: str | None = None
    width_inches: PositiveNumber | None = None
    options: ChartStyle = Field(default_factory=ChartStyle)

    @model_validator(mode="after")
    def sequence_is_consistent(self):
        ids = [p.id for p in self.participants]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate sequence participant id")
        known = set(ids)
        depth: dict[str, int] = {pid: 0 for pid in ids}

        def walk(events: list[SequenceEvent]) -> None:
            for event in events:
                if isinstance(event, SequenceMessage):
                    if event.from_id not in known or event.to_id not in known:
                        raise ValueError("sequence message references unknown participant")
                    if event.activate_target:
                        depth[event.to_id] += 1
                    if event.deactivate_source:
                        if depth[event.from_id] <= 0:
                            raise ValueError(f"cannot deactivate inactive participant {event.from_id!r}")
                        depth[event.from_id] -= 1
                elif isinstance(event, SequenceNote):
                    if any(p not in known for p in event.participants):
                        raise ValueError("sequence note references unknown participant")
                    if event.position != "over" and len(event.participants) != 1:
                        raise ValueError("left_of/right_of sequence notes take one participant")
                elif isinstance(event, SequenceActivation):
                    if event.participant not in known:
                        raise ValueError("sequence activation references unknown participant")
                    if event.active:
                        depth[event.participant] += 1
                    else:
                        if depth[event.participant] <= 0:
                            raise ValueError(f"cannot deactivate inactive participant {event.participant!r}")
                        depth[event.participant] -= 1
                elif isinstance(event, SequenceBlock):
                    saved = dict(depth)
                    walk(event.events)
                    if event.branches:
                        # Independent alt/else branches share entry activation depth.
                        branch_end = dict(depth)
                        for branch in event.branches:
                            depth.clear()
                            depth.update(saved)
                            walk(branch.events)
                        depth.clear()
                        depth.update(branch_end)

        walk(self.events)
        return self


ClassVisibility = Literal["+", "-", "#", "~"]


class ClassMember(StrictModel):
    name: str = Field(min_length=1)
    visibility: ClassVisibility | None = None
    member_type: str | None = None
    kind: Literal["field", "method"] = "field"
    parameters: str | None = None


class ClassNode(StrictModel):
    name: str = Field(min_length=1)
    stereotype: str | None = None
    fields: list[ClassMember] = Field(default_factory=list)
    methods: list[ClassMember] = Field(default_factory=list)


ClassRelationKind = Literal[
    "inheritance",
    "composition",
    "aggregation",
    "association",
    "dependency",
    "realization",
]


class ClassRelation(StrictModel):
    source: str = Field(min_length=1)
    target: str = Field(min_length=1)
    kind: ClassRelationKind = "association"
    label: str = ""
    source_cardinality: str | None = None
    target_cardinality: str | None = None


class ClassFigure(StrictModel):
    id: str
    type: Literal["class"]
    classes: list[ClassNode] = Field(min_length=1)
    relations: list[ClassRelation] = Field(default_factory=list)
    caption: str | None = None
    title: str | None = None
    width_inches: PositiveNumber | None = None
    options: ChartStyle = Field(default_factory=ChartStyle)

    @model_validator(mode="after")
    def class_diagram_is_consistent(self):
        names = [cls.name for cls in self.classes]
        if len(names) != len(set(names)):
            raise ValueError("duplicate class name")
        known = set(names)
        for rel in self.relations:
            if rel.source not in known or rel.target not in known:
                raise ValueError("class relation references unknown class")
        return self


class StateNode(StrictModel):
    id: str = Field(min_length=1)
    label: str | None = None
    kind: Literal["state", "start", "end", "composite"] = "state"
    parent: str | None = None


class StateTransition(StrictModel):
    source: str = Field(min_length=1)
    target: str = Field(min_length=1)
    label: str = ""


class StateFigure(StrictModel):
    id: str
    type: Literal["state"]
    states: list[StateNode] = Field(min_length=1)
    transitions: list[StateTransition] = Field(default_factory=list)
    caption: str | None = None
    title: str | None = None
    width_inches: PositiveNumber | None = None
    options: ChartStyle = Field(default_factory=ChartStyle)

    @model_validator(mode="after")
    def state_diagram_is_consistent(self):
        ids = [state.id for state in self.states]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate state id")
        by_id = {state.id: state for state in self.states}
        for state in self.states:
            if state.parent is not None:
                if state.parent not in by_id:
                    raise ValueError(f"state {state.id!r} references unknown parent {state.parent!r}")
                if by_id[state.parent].kind != "composite":
                    raise ValueError(f"state parent {state.parent!r} must have kind='composite'")
                cur = state.parent
                seen = {state.id}
                while cur is not None:
                    if cur in seen:
                        raise ValueError("state parent cycle")
                    seen.add(cur)
                    cur = by_id[cur].parent
        for tr in self.transitions:
            if tr.source not in by_id or tr.target not in by_id:
                raise ValueError("state transition references unknown state")
            if by_id[tr.target].kind == "start":
                raise ValueError("state transition cannot target a start pseudostate")
            if by_id[tr.source].kind == "end":
                raise ValueError("state transition cannot originate from an end pseudostate")
        return self


class ErAttribute(StrictModel):
    data_type: str = Field(min_length=1)
    name: str = Field(min_length=1)
    keys: list[Literal["PK", "FK", "UK"]] = Field(default_factory=list)
    comment: str | None = None


class ErEntity(StrictModel):
    name: str = Field(min_length=1)
    attributes: list[ErAttribute] = Field(default_factory=list)


class ErRelation(StrictModel):
    left: str = Field(min_length=1)
    right: str = Field(min_length=1)
    left_cardinality: Literal["||", "|o", "o|", "}|", "|{", "}o", "o{"]
    right_cardinality: Literal["||", "|o", "o|", "}|", "|{", "}o", "o{"]
    style: Literal["solid", "dashed"] = "solid"
    label: str = ""


class ErFigure(StrictModel):
    id: str
    type: Literal["er"]
    entities: list[ErEntity] = Field(min_length=1)
    relations: list[ErRelation] = Field(default_factory=list)
    caption: str | None = None
    title: str | None = None
    width_inches: PositiveNumber | None = None
    options: ChartStyle = Field(default_factory=ChartStyle)

    @model_validator(mode="after")
    def er_is_consistent(self):
        names = [e.name for e in self.entities]
        if len(names) != len(set(names)):
            raise ValueError("duplicate ER entity name")
        known = set(names)
        for rel in self.relations:
            if rel.left not in known or rel.right not in known:
                raise ValueError("ER relation references unknown entity")
        return self


FigureResource = Annotated[
    ImageFigure
    | BarFigure
    | HorizontalBarFigure
    | PieFigure
    | StructureFigure
    | SequenceFigure
    | ErFigure
    | ClassFigure
    | StateFigure
    | LineFigure
    | AnalysisFigure
    | MultiSeriesFigure
    | ComboFigure
    | ScatterFigure
    | MultiScatterFigure
    | RadarFigure
    | HistogramFigure
    | BoxPlotFigure
    | HeatmapFigure
    | GanttFigure,
    Field(discriminator="type"),
]
FigureResource = extend("chart", ChartBase, FigureResource)


class ResourcesConfig(StrictModel):
    tables: list[TableResource] = Field(default_factory=list)
    figures: list[FigureResource] = Field(default_factory=list)

    @model_validator(mode="after")
    def ids_are_unique(self):
        table_ids = [table.id for table in self.tables]
        figure_ids = [figure.id for figure in self.figures]
        if len(table_ids) != len(set(table_ids)):
            raise ValueError("duplicate table resource id")
        if len(figure_ids) != len(set(figure_ids)):
            raise ValueError("duplicate figure resource id")
        return self


class ColumnFormat(StrictModel):
    precision: Precision | None = None
    comma: bool = False
    space: bool = False
    plus: bool = False
    prefix: str = ""
    suffix: str = ""


class DatasetTable(StrictModel):
    id: str
    dataset: Key
    columns: list[Column] | None = Field(default=None, min_length=1)
    headers: Labels | None = None
    caption: str | None = None
    column_widths_cm: list[PositiveNumber] | None = None
    column_formats: dict[Column, ColumnFormat] = Field(default_factory=dict)
    markup: Literal["markdown"] | None = None
    math: MathFormat | None = None


class DatasetChart(ChartBase):
    dataset: Key


class CategoryBinding(DatasetChart):
    type: Literal["line", "bar", "horizontal_bar", "area", "pareto", "waterfall"]
    labels: Column
    values: Column
    colors: list[Color] | None = None


class PieBinding(DatasetChart):
    type: Literal["pie", "donut"]
    labels: Column
    values: Column
    colors: list[Color] | None = None
    options: PieOptions = Field(default_factory=PieOptions)


class MultiSeriesBinding(DatasetChart):
    type: Literal["grouped_bar", "stacked_bar", "stacked_horizontal_bar", "stacked_bar_100", "multi_line"]
    options: MultiSeriesOptions = Field(default_factory=MultiSeriesOptions)
    labels: Column
    series: dict[Column, Column] = Field(min_length=1)
    colors: list[Color] | None = None


class RadarBinding(DatasetChart):
    type: Literal["radar"]
    options: RadarOptions = Field(default_factory=RadarOptions)
    labels: Column
    values: Column | None = None
    series: dict[Column, Column] | None = Field(default=None, min_length=1)
    colors: list[Color] | None = None

    @model_validator(mode="after")
    def one_target(self):
        if (self.values is None) == (self.series is None):
            raise ValueError("radar binding requires exactly one of values or series")
        return self


class ComboBinding(DatasetChart):
    type: Literal["combo"]
    options: ComboOptions = Field(default_factory=ComboOptions)
    labels: Column
    bars: Column
    line: Column
    bar_label: str | None = None
    line_label: str | None = None
    colors: list[Color] | None = None


class BoxPlotBinding(DatasetChart):
    type: Literal["boxplot"]
    series: dict[Column, Column] = Field(min_length=1)


class ScatterBinding(DatasetChart):
    type: Literal["scatter"]
    x: Column
    y: Column


class ScatterSeriesBinding(StrictModel):
    x: Column
    y: Column


class MultiScatterBinding(DatasetChart):
    type: Literal["multi_scatter"]
    options: MultiSeriesOptions = Field(default_factory=MultiSeriesOptions)
    x: Column | None = None
    y: Column | None = None
    group: Column | None = None
    series: dict[Column, ScatterSeriesBinding] | None = Field(default=None, min_length=1)
    colors: list[Color] | None = None
    trendline: bool = False

    @model_validator(mode="after")
    def valid_binding(self):
        grouped = self.x is not None or self.y is not None or self.group is not None
        if grouped and self.series is not None:
            raise ValueError("multi_scatter binding cannot combine x/y/group with series")
        if grouped:
            if not (self.x and self.y and self.group):
                raise ValueError("multi_scatter grouped binding requires x, y and group")
        elif self.series is None:
            raise ValueError("multi_scatter binding requires either x/y/group or series")
        return self


class HistogramBinding(DatasetChart):
    type: Literal["histogram"]
    values: Column
    bins: PositiveInt = Field(default=10, le=10000)


class HeatmapBinding(DatasetChart):
    type: Literal["heatmap"]
    columns: list[Column] = Field(min_length=1)
    rows: Column


class GanttBinding(DatasetChart):
    type: Literal["gantt"]
    labels: Column
    starts: Column
    durations: Column


class AutoBinding(DatasetChart):
    type: Literal["auto"]
    purpose: Literal["comparison", "trend", "distribution", "relationship", "composition"]
    options: ChartStyle = Field(default_factory=ChartStyle)


FigureBinding = Annotated[
    CategoryBinding
    | PieBinding
    | MultiSeriesBinding
    | RadarBinding
    | ComboBinding
    | BoxPlotBinding
    | ScatterBinding
    | MultiScatterBinding
    | HistogramBinding
    | HeatmapBinding
    | GanttBinding
    | AutoBinding,
    Field(discriminator="type"),
]


class MermaidFigure(StrictModel):
    type: Literal["mermaid"]
    id: str
    source: str | None = None
    path: Path | None = None
    title: str | None = None
    caption: str | None = None
    width_inches: PositiveNumber | None = None
    options: ChartStyle = Field(default_factory=ChartStyle)

    @model_validator(mode="after")
    def one_input(self):
        if (self.path is None) == (self.source is None):
            raise ValueError("Mermaid requires exactly one of source or path")
        if self.path is not None and self.path.suffix.lower() not in {".mmd", ".mermaid"}:
            raise ValueError("Mermaid file requires .mmd or .mermaid")
        return self


def _binding_type(value) -> str:
    if isinstance(value, MermaidFigure) or isinstance(value, dict) and value.get("type") == "mermaid":
        return "mermaid"
    if isinstance(value, (DatasetChart, DatasetTable)) or isinstance(value, dict) and "dataset" in value:
        return "dataset"
    return "inline"


TableInput = Annotated[
    Annotated[TableResource, Tag("inline")] | Annotated[DatasetTable, Tag("dataset")],
    Discriminator(_binding_type),
]
FigureInput = Annotated[
    Annotated[FigureResource, Tag("inline")]
    | Annotated[FigureBinding, Tag("dataset")]
    | Annotated[MermaidFigure, Tag("mermaid")],
    Discriminator(_binding_type),
]


class ResourceInputs(StrictModel):
    """External JSON before resolving columns and applying chart defaults."""

    tables: list[TableInput] = Field(default_factory=list)
    figures: list[FigureInput] = Field(default_factory=list)
