"""Common properties of a project, independent of the Office renderer."""

from pathlib import Path
from typing import Any, Literal

from pydantic import Field, model_validator

from .common import RootConfigModel
from .rules import RuleSet


class ProjectBase(RootConfigModel):
    base_template: Path | None = None
    variables: dict[str, Any] = Field(default_factory=dict)
    rules: list[RuleSet] = Field(default_factory=list)


class Workspace(RootConfigModel):
    kind: Literal["project"]
    document: Path | None = None
    presentation: Path | None = None
    exports: list[Literal["html", "pdf", "report", "charts"]] = Field(default_factory=list)

    @model_validator(mode="after")
    def at_least_one_target(self):
        if not self.document and not self.presentation:
            raise ValueError("project requires a document or presentation")
        return self
