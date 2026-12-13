"""Standalone chart projects accept the same inputs as document and slide projects."""

from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from .common import RootConfigModel
from .data import ChartStyle, Datasets, Metrics, Units
from .resources import ResourceInputs


class ChartsConfig(RootConfigModel):
    kind: Literal["charts"]
    resources: ResourceInputs | Path
    variables: dict[str, Any] | Path = Field(default_factory=dict)
    units: Units | Path = Field(default_factory=dict)
    datasets: Datasets | Path = Field(default_factory=dict)
    metrics: Metrics | Path = Field(default_factory=dict)
    chart_style: ChartStyle | Path = Field(default_factory=ChartStyle)
    output: Path = Path("output/charts")
