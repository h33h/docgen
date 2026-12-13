"""Portable, declarative checks. Rules never evaluate user code."""

from typing import Literal

from pydantic import Field, NonNegativeInt, model_validator

from .common import RootConfigModel, StrictModel
from .style_common import PositiveNumber

Severity = Literal["warning", "error"]


class Limit(StrictModel):
    measure: Literal[
        "sections",
        "characters",
        "words",
        "keywords",
        "citations",
        "tables",
        "figures",
        "formulas",
        "listings",
        "slides",
        "seconds",
        "pages",
        "text_pages",
    ]
    exclude_roles: list[str] = Field(default_factory=list)
    role: str | None = None
    block_role: str | None = None
    minimum: NonNegativeInt | None = None
    maximum: NonNegativeInt | None = None
    severity: Severity = "error"

    @model_validator(mode="after")
    def bounds(self):
        if self.minimum is None and self.maximum is None:
            raise ValueError("specify minimum or maximum")
        if self.minimum is not None and self.maximum is not None and self.minimum > self.maximum:
            raise ValueError("minimum must not exceed maximum")
        if self.role and self.measure in {"slides", "seconds", "citations"}:
            raise ValueError(f"{self.measure} applies to the whole project")
        if self.exclude_roles and self.measure != "text_pages":
            raise ValueError("exclude_roles requires text_pages")
        if self.role and self.role in self.exclude_roles:
            raise ValueError("cannot exclude the role being counted")
        if self.block_role and self.measure in {
            "sections",
            "slides",
            "seconds",
            "citations",
            "pages",
            "text_pages",
        }:
            raise ValueError(f"{self.measure} cannot filter blocks")
        return self


class HeadingRules(StrictModel):
    hierarchy: bool = False
    initial_capital: bool = False
    no_final_period: bool = False
    min_lines_after: NonNegativeInt = 3
    min_subsections: int | None = Field(default=None, ge=2)
    forbid_consecutive: bool = False


class ListPunctuationRules(StrictModel):
    lowercase_start: bool = True
    item_semicolon: bool = True
    final_period: bool = True


class SectionRule(StrictModel):
    unique: bool = False
    new_page: bool = False
    title: bool = False
    required_blocks: list[str] = Field(default_factory=list)
    uppercase_blocks: list[str] = Field(default_factory=list)
    last_block: str | None = None
    show_number: bool | None = None
    start: int | None = Field(default=None, ge=1)


class RuleSet(RootConfigModel):
    headings: HeadingRules | None = None
    list_punctuation: bool | ListPunctuationRules = False
    section_rules: dict[str, SectionRule] = Field(default_factory=dict)
    mentions_before: bool = False
    require_figure_captions: bool = False
    check_abbreviations: bool = False
    ignore_abbreviations: list[str] = Field(default_factory=list)
    forbid_unused: list[Literal["references", "tables", "figures", "footnotes"]] = Field(default_factory=list)
    required_variables: list[str] = Field(default_factory=list)
    required_sections: list[str] = Field(default_factory=list)
    order: list[str] = Field(default_factory=list)
    minimum_image_dpi: PositiveNumber | None = None
    minimum_font_pt: PositiveNumber | None = None
    style: dict = Field(default_factory=dict)
    require_mentions: bool = False
    require_slide_notes: bool = False
    limits: list[Limit] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_order(self):
        if len(set(self.order)) != len(self.order):
            raise ValueError("section order must not contain duplicates")
        if len(set(self.forbid_unused)) != len(self.forbid_unused):
            raise ValueError("forbid_unused must not contain duplicates")
        return self

    def validate_for(self, kind, style_type):
        if kind == "document" and self.require_slide_notes:
            raise ValueError("require_slide_notes requires a presentation")
        if kind == "presentation" and (
            self.required_sections
            or self.order
            or self.require_mentions
            or self.minimum_image_dpi
            or self.headings
            or self.list_punctuation
            or self.section_rules
            or self.mentions_before
            or self.require_figure_captions
            or self.check_abbreviations
            or self.ignore_abbreviations
            or any(item in {"references", "footnotes"} for item in self.forbid_unused)
        ):
            raise ValueError("section and mention rules require a document")
        for limit in self.limits:
            if (limit.measure in {"slides", "seconds"}) != (kind == "presentation"):
                raise ValueError(f"{limit.measure} limit incompatible with {kind}")
        if self.style:
            style_type.model_validate({"kind": f"{kind}_style", **self.style})
