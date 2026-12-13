"""Common properties of a project, independent of the Office renderer."""

from pathlib import Path
from typing import Any, Literal

from pydantic import Field, model_validator

from .common import RootConfigModel
from .data import Key
from .rules import RuleSet


class ProjectBase(RootConfigModel):
    base_template: Path | None = None
    source_document: Path | None = None
    variables: dict[str, Any] = Field(default_factory=dict)
    rules: list[RuleSet] = Field(default_factory=list)


class Workspace(RootConfigModel):
    kind: Literal["project"]
    document: Path | None = None
    presentation: Path | None = None
    targets: dict[Key, Path] | None = None
    exports: list[Literal["html", "pdf", "report", "charts", "speech"]] = Field(default_factory=list)

    @model_validator(mode="after")
    def at_least_one_target(self):
        has_legacy = self.document is not None or self.presentation is not None
        if self.targets is not None:
            if has_legacy:
                raise ValueError("use either 'targets' or 'document'/'presentation', not both")
            if not self.targets:
                raise ValueError("project targets cannot be empty")
            if "all" in self.targets:
                raise ValueError("target name 'all' is reserved")
        elif not has_legacy:
            raise ValueError("project requires a document, presentation, or targets")
        return self

    def target_entries(self) -> dict[str, Path]:
        if self.targets is not None:
            return dict(self.targets)
        result: dict[str, Path] = {}
        if self.document is not None:
            result["document"] = self.document
        if self.presentation is not None:
            result["presentation"] = self.presentation
        return result
