"""Portable dataset, calculation and chart appearance contracts."""

from pathlib import Path
from typing import Annotated, Literal

from matplotlib.colors import is_color_like
from pydantic import (
    AfterValidator,
    Discriminator,
    Field,
    StrictInt,
    Tag,
    model_validator,
)

from .common import StrictModel
from .style_common import FontName, PositiveNumber

Key = Annotated[str, Field(pattern=r"^[\w-]+$")]
Column = Annotated[str, Field(min_length=1)]
Number = Annotated[float, Field(strict=True, allow_inf_nan=False)]
NumericBound = StrictInt | Number
Cell = str | StrictInt | Number
BinaryOperation = Literal["add", "subtract", "multiply", "divide", "percent", "percent_change"]
Operation = Literal[
    "count", "min", "max", "mean", "median", "sum", "stdev", "variance", "first", "last", "percentile"
]
Precision = Annotated[int, Field(ge=0, le=15)]
Percentile = (
    Annotated[StrictInt, Field(ge=0, le=100)]
    | Annotated[float, Field(strict=True, ge=0, le=100, allow_inf_nan=False)]
)


class FilterPredicate(StrictModel):
    gt: NumericBound | None = None
    gte: NumericBound | None = None
    lt: NumericBound | None = None
    lte: NumericBound | None = None
    ne: Cell | None = None
    in_: list[Cell] | None = Field(default=None, alias="in", min_length=1)
    contains: str | None = None

    @model_validator(mode="after")
    def non_empty_predicate(self):
        if all(getattr(self, name) is None for name in type(self).model_fields):
            raise ValueError("filter predicate must specify at least one operator")
        return self


Where = dict[Column, Cell | FilterPredicate]


class Dataset(StrictModel):
    columns: list[Column] = Field(min_length=1)
    rows: list[list[Cell]] = Field(min_length=1)

    @model_validator(mode="after")
    def rectangular(self):
        if len(set(self.columns)) < len(self.columns) or any(not name.strip() for name in self.columns):
            raise ValueError("dataset columns must be nonempty and unique")
        for index, row in enumerate(self.rows, 1):
            if len(row) != len(self.columns):
                raise ValueError(f"dataset row {index} must have {len(self.columns)} cells")
        return self


class DatasetFile(StrictModel):
    path: Path
    sheet: Column | None = None
    delimiter: Literal[",", ";", "\t", "|"] | None = None

    @model_validator(mode="after")
    def file_options_match(self):
        suffix = self.path.suffix.lower()
        if suffix not in (".csv", ".tsv", ".xlsx", ".json"):
            raise ValueError("dataset file must have a .csv, .tsv, .xlsx or .json extension")
        if self.sheet and suffix != ".xlsx":
            raise ValueError("sheet is only supported for .xlsx")
        if self.delimiter and suffix not in (".csv", ".tsv"):
            raise ValueError("delimiter is only supported for .csv and .tsv")
        return self


class Aggregation(StrictModel):
    operation: Operation
    column: Column
    p: Percentile | None = None
    round: Precision | None = None

    @model_validator(mode="after")
    def valid_percentile(self):
        if self.operation == "percentile" and self.p is None:
            raise ValueError("percentile requires p between 0 and 100")
        if self.operation != "percentile" and self.p is not None:
            raise ValueError("p is only supported for percentile")
        return self


class ComputedColumn(StrictModel):
    operation: BinaryOperation
    left: Column | NumericBound
    right: Column | NumericBound
    round: Precision | None = None


class DatasetJoin(StrictModel):
    right: Key
    on: Column | Annotated[list[Column], Field(min_length=1)]
    how: Literal["inner", "left"] = "inner"
    right_suffix: Annotated[str, Field(min_length=1)] = "_right"


class DatasetView(StrictModel):
    source: Key
    join: DatasetJoin | None = None
    where: Where = Field(default_factory=dict)
    computed_columns: dict[Column, ComputedColumn] = Field(default_factory=dict)
    group_by: list[Column] = Field(default_factory=list)
    aggregates: dict[Column, Aggregation] = Field(default_factory=dict)
    sort_by: Column | None = None
    descending: bool = False
    limit: Annotated[StrictInt, Field(gt=0)] | None = None

    @model_validator(mode="after")
    def valid_view(self):
        if self.group_by and not self.aggregates:
            raise ValueError("group_by requires aggregates")
        if self.descending and not self.sort_by:
            raise ValueError("descending requires sort_by")
        if len(set(self.group_by)) != len(self.group_by) or set(self.group_by) & self.aggregates.keys():
            raise ValueError("grouped column names must be unique")
        if set(self.computed_columns) & (set(self.group_by) | set(self.aggregates)):
            raise ValueError("computed column names must not collide with grouped or aggregated columns")
        return self


class AggregateMetric(StrictModel):
    operation: Operation
    source: Annotated[str, Field(pattern=r"^[\w-]+\..+$")]
    where: Where = Field(default_factory=dict)
    p: Percentile | None = None
    round: Precision | None = None

    @model_validator(mode="after")
    def valid_percentile(self):
        if self.operation == "percentile" and self.p is None:
            raise ValueError("percentile requires p between 0 and 100")
        if self.operation != "percentile" and self.p is not None:
            raise ValueError("p is only supported for percentile")
        return self


class DerivedMetric(StrictModel):
    operation: BinaryOperation
    source: Key | Number
    other: Key | Number
    round: Precision | None = None


Metric = Annotated[AggregateMetric | DerivedMetric, Field(discriminator="operation")]


def _color(value: str) -> str:
    if not is_color_like(value):
        raise ValueError("invalid Matplotlib color")
    return value


Color = Annotated[str, AfterValidator(_color)]


ChartDimension = Annotated[float, Field(gt=0, le=56, allow_inf_nan=False)]


class ChartStyle(StrictModel):
    figsize: tuple[ChartDimension, ChartDimension] = (10, 7)
    dpi: int = Field(default=300, gt=0, le=1200)
    font_name: FontName | None = None
    font_size_pt: PositiveNumber | None = None
    palette: list[Color] | None = Field(default=None, min_length=1)
    background_color: Color = "white"
    foreground_color: Color | None = None
    transparent: bool = False
    monochrome: bool = False
    vector: bool = False


def _dataset_type(value) -> str:
    if isinstance(value, DatasetFile) or isinstance(value, dict) and "path" in value:
        return "file"
    if isinstance(value, DatasetView) or isinstance(value, dict) and "source" in value:
        return "view"
    return "inline"


DatasetInput = Annotated[
    Annotated[Dataset, Tag("inline")]
    | Annotated[DatasetFile, Tag("file")]
    | Annotated[DatasetView, Tag("view")],
    Discriminator(_dataset_type),
]
Datasets = dict[Key, DatasetInput]
Metrics = dict[Key, Metric]


Units = dict[Annotated[str, Field(pattern=r"^[\w-]+\..+$")], Annotated[str, Field(pattern=r"\S")]]


class DataConfig(StrictModel):
    units: Units = Field(default_factory=dict)
    datasets: Datasets = Field(default_factory=dict)
    metrics: Metrics = Field(default_factory=dict)
    chart_style: ChartStyle = Field(default_factory=ChartStyle)
