"""Common properties of a project, independent of the Office renderer."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Any, Literal

from pydantic import Field, model_validator

from .common import RootConfigModel, StrictModel
from .data import Key
from .rules import RuleSet

_KEY_PATTERN = re.compile(r"^[\w-]+$")
_VAR_SEGMENT = re.compile(r"^[\w-]+$")


class BuildProfile(StrictModel):
    """Named tag filter and variable overrides applied at build/check time."""

    include_tags: list[Key] = Field(default_factory=list)
    exclude_tags: list[Key] = Field(default_factory=list)
    variables: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def no_conflicting_tags(self):
        overlap = sorted(set(self.include_tags) & set(self.exclude_tags))
        if overlap:
            raise ValueError(f"conflicting tags in include_tags and exclude_tags: {', '.join(overlap)}")
        return self


@dataclass(frozen=True)
class BuildOptions:
    """Ephemeral build-time selection and overrides (never mutates files on disk)."""

    profile: str | None = None
    include_tags: tuple[str, ...] = ()
    exclude_tags: tuple[str, ...] = ()
    variables: dict[str, Any] = field(default_factory=dict)
    no_cache: bool = False

    def __post_init__(self):
        if self.profile is not None and not _KEY_PATTERN.fullmatch(self.profile):
            raise ValueError(f"invalid profile name: {self.profile!r}")
        for tag in (*self.include_tags, *self.exclude_tags):
            if not _KEY_PATTERN.fullmatch(tag):
                raise ValueError(f"invalid tag name: {tag!r}")
        overlap = sorted(set(self.include_tags) & set(self.exclude_tags))
        if overlap:
            raise ValueError(f"conflicting tags in --tag and --exclude-tag: {', '.join(overlap)}")


def parse_var_overrides(pairs: Sequence[str]) -> dict[str, Any]:
    """Parse repeatable KEY=VALUE CLI flags, supporting dot-separated nested keys."""
    result: dict[str, Any] = {}
    for entry in pairs:
        if "=" not in entry:
            raise ValueError(f"variable override must use KEY=VALUE syntax: {entry!r}")
        key, value = entry.split("=", 1)
        if not key:
            raise ValueError(f"variable override requires a non-empty key: {entry!r}")
        segments = key.split(".")
        if any(not seg or not _VAR_SEGMENT.fullmatch(seg) for seg in segments):
            raise ValueError(f"invalid variable override key: {key!r}")
        cursor = result
        for idx, segment in enumerate(segments[:-1]):
            existing = cursor.get(segment)
            if existing is None:
                cursor[segment] = {}
                cursor = cursor[segment]
            elif isinstance(existing, dict):
                cursor = existing
            else:
                path = ".".join(segments[: idx + 1])
                raise ValueError(f"conflicting variable override for {path!r}: scalar vs object")
        leaf = segments[-1]
        if isinstance(cursor.get(leaf), dict):
            raise ValueError(f"conflicting variable override for {key!r}: object vs scalar")
        cursor[leaf] = value
    return result


class ProjectBase(RootConfigModel):
    base_template: Path | None = None
    source_document: Path | None = None
    variables: dict[str, Any] = Field(default_factory=dict)
    profiles: dict[Key, BuildProfile] = Field(default_factory=dict)
    rules: list[RuleSet] = Field(default_factory=list)


class Workspace(RootConfigModel):
    kind: Literal["project"]
    document: Path | None = None
    presentation: Path | None = None
    targets: dict[Key, Path] | None = None
    exports: list[Literal["html", "pdf", "report", "charts", "speech", "manifest", "update_fields"]] = Field(
        default_factory=list
    )
    profiles: dict[Key, BuildProfile] = Field(default_factory=dict)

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
