"""Diagnostics over fully resolved models, independent of file generation."""

from __future__ import annotations

import re

from PIL import Image

from docgen.config.citations import (
    FOOTNOTE_PATTERN,
    iter_citation_ids,
    iter_citation_text,
)
from docgen.config.common import StrictModel
from docgen.config.document import DocumentConfig, section_blocks
from docgen.config.loader import LoadedProject
from docgen.config.presentation import presentation_warnings
from docgen.config.rules import Severity
from docgen.project.markdown import visible_text
from docgen.resources import ResourceRegistry

from .spacing import normalize


class Issue(StrictModel):
    code: str
    message: str
    source: str
    path: str
    severity: Severity = "warning"


def _mismatches(actual, expected, path):
    for name, value in expected.items():
        field = f"{path}.{name}"
        found = actual.get(name)
        if isinstance(value, dict) and isinstance(found, dict):
            yield from _mismatches(found, value, field)
        elif found != value:
            yield field, value, found


def _role(section):
    return section.role or section.type


def _count(config, limit):
    if limit.measure == "slides":
        return len(config.slides)
    if limit.measure == "seconds":
        return sum(slide.duration_seconds or 0 for slide in config.slides)
    if limit.measure == "citations":
        return len({key for text in iter_citation_text(config) for key in iter_citation_ids(text)})
    sections = [s for s in config.sections if not limit.role or _role(s) == limit.role]
    if limit.measure == "sections":
        return len(sections)
    blocks = [b for s in sections for b in section_blocks(s)]
    if limit.block_role:
        blocks = [b for b in blocks if b.role == limit.block_role]
    if limit.measure in ("tables", "figures", "formulas"):
        return sum(block.type == limit.measure[:-1] for block in blocks)
    if limit.measure == "listings":
        return sum(block.type == "code" for block in blocks)
    texts = []
    for block in blocks:
        if block.type in ("paragraph", "bullet_list", "numbered_list"):
            values = [block.text] if block.type == "paragraph" else block.items
            texts.extend(FOOTNOTE_PATTERN.sub("", visible_text(value, block.markup)) for value in values)
    text = " ".join(texts)
    if limit.measure == "characters":
        return len(text)
    if limit.measure == "words":
        return len(text.split())
    return sum(bool(word.strip()) for phrase in texts for word in phrase.split(","))


def _has_variable(variables: dict, name: str) -> bool:
    if not name or not name.strip():
        return False
    value: object = variables
    for part in [name] if name in variables else name.split("."):
        if not isinstance(value, dict) or part not in value:
            return False
        value = value[part]
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return False
    return bool(str(value).strip())


def _rules(config, rule, emit):
    for name in rule.required_variables:
        if _has_variable(config.variables, name):
            continue
        emit("required_variable", f"variables.{name}", f"Missing required variable: {name}", "error")
    style = config.style_profile
    for field, expected, actual in _mismatches(style.model_dump(mode="json"), rule.style, "style_profile"):
        emit("style", field, f"Expected {expected}, found {actual}", "error")
    if rule.minimum_font_pt:

        def verify_size(size, path):
            if size is not None and size < rule.minimum_font_pt:
                emit(
                    "minimum_font",
                    path,
                    f"{size:g} pt is below {rule.minimum_font_pt:g} pt",
                    "error",
                )

        for name, text_style in style.styles:
            size = text_style.font_size_pt or style.styles.body.font_size_pt
            verify_size(size, f"style_profile.styles.{name}.font_size_pt")
        if isinstance(config, DocumentConfig):
            for i, section in enumerate(config.sections):
                for j, block in enumerate(section_blocks(section)):
                    if block.type != "form":
                        continue
                    for r, row in enumerate(block.rows):
                        for c, cell in enumerate(row):
                            verify_size(
                                cell.font_size_pt, f"sections.{i}.content.{j}.rows.{r}.{c}.font_size_pt"
                            )
    for limit in rule.limits:
        if limit.measure in {"pages", "text_pages"}:
            continue
        n = _count(config, limit)
        bounds = (("minimum", limit.minimum, n.__lt__), ("maximum", limit.maximum, n.__gt__))
        for name, value, exceeds in bounds:
            if value is not None and exceeds(value):
                emit(
                    "limit." + limit.measure,
                    limit.role or limit.measure,
                    f"{limit.measure}: {n}, {name} {value}",
                    limit.severity,
                )
    if not isinstance(config, DocumentConfig):
        return
    from .structure import structure_checks

    structure_checks(config, rule, emit)
    roles = [_role(s) for s in config.sections]
    for role in rule.required_sections:
        if role not in roles:
            emit("required_section", "sections", f"Missing section: {role}", "error")
    positions = [rule.order.index(r) for r in roles if r in rule.order]
    if positions != sorted(positions):
        emit("section_order", "sections", f"Expected order: {', '.join(rule.order)}", "error")
    if rule.require_mentions or rule.mentions_before:
        from .structure import referenced_ids

        refs = referenced_ids(config)
        for i, section in enumerate(config.sections):
            for j, block in enumerate(section_blocks(section)):
                if block.type in {"figure", "table"} and (block.id or block.ref) not in refs:
                    emit(
                        "missing_mention",
                        f"sections.{i}.content.{j}",
                        f"No reference to {block.type} {block.id or block.ref}",
                        "error",
                    )
                elif block.type == "code":
                    is_listing = bool(block.id or block.caption or config.numbering.listings != "off")
                    if is_listing and (not block.id or block.id not in refs):
                        label = block.id or f"#{j + 1}"
                        emit(
                            "missing_mention",
                            f"sections.{i}.content.{j}",
                            f"No reference to listing {label}",
                            "error",
                        )


def _document(config, emit, typography):
    used = set()
    resources = ResourceRegistry(config.resources)
    min_dpi = max((r.minimum_image_dpi or 0 for r in config.rules), default=0)
    page = config.style_profile.page
    for i, section in enumerate(config.sections):
        path = f"sections.{i}"
        if section.page:
            page = section.page.layout(config.style_profile.page)
        width = page.dimensions_cm[0] - page.margins.left_cm - page.margins.right_cm
        if section.type == "content" and not section_blocks(section):
            emit("empty_section", path, "Empty section")
        for j, block in enumerate(section_blocks(section)):
            here = f"{path}.content.{j}"
            if block.type in ("figure", "table"):
                used.add((block.type, block.ref))
            if block.type == "table":
                columns = resources.table(block.ref).column_widths_cm
                if columns and sum(columns) > width + 1e-6:
                    emit("table_width", here, f"Table wider than the {width:g} cm text area")
            elif block.type == "figure":
                figure = resources.figure(block.ref)
                inches = (
                    block.width_inches or figure.width_inches or config.style_profile.figures.width_inches
                )
                if inches * 2.54 > width + 1e-6:
                    emit("figure_width", here, f"Figure wider than the {width:g} cm text area")
                if min_dpi and figure.type == "image":
                    with Image.open(figure.path) as pic:
                        dpi = pic.width / inches
                    if dpi < min_dpi:
                        emit("image_resolution", here, f"Effective {dpi:.0f} dpi is below {min_dpi:g} dpi")
            texts = []
            if block.type == "paragraph":
                texts = [block.text]
            elif block.type in ("numbered_list", "bullet_list"):
                texts = block.items
            for text in texts:
                if re.search(r"\{\{(?!(?:cite|ref|field|footnote):)[\w.-]+:", text):
                    emit("placeholder", here, "Unresolved placeholder", "error")
                if normalize(text, typography) != text:
                    emit("spacing", here, f"Suggested spacing: {normalize(text, typography)}")
    citations = {key for text in iter_citation_text(config) for key in iter_citation_ids(text)}
    seen = set()
    for i, ref in enumerate(config.references):
        if ref.id not in citations:
            emit("unused_reference", f"references.{i}", f"Unused source: {ref.id}")
        key = " ".join(config.bibliography_style.format_entry(ref).casefold().split())
        if key in seen:
            emit("duplicate_reference", f"references.{i}", f"Possible duplicate: {ref.id}")
        seen.add(key)
    for key in ("figure", "table"):
        for i, item in enumerate(getattr(config.resources, key + "s")):
            if (key, item.id) not in used:
                emit("unused_resource", f"resources.{key}s.{i}", f"Unused {key}: {item.id}")


def check(project: LoadedProject, *, typography=False) -> list[Issue]:
    issues = []

    def emit(code, path, message, severity="warning"):
        match = re.match(r"sections\.(\d+)\.content", path)
        source = project.origins.get(int(match[1]), project.source) if match else project.source
        issues.append(Issue(code=code, source=str(source), path=path, message=message, severity=severity))

    config = project.config
    if isinstance(config, DocumentConfig):
        _document(config, emit, typography)
    else:
        for path, message in presentation_warnings(config):
            emit("slide_layout", path, message)
    for rule in config.rules:
        _rules(config, rule, emit)
    from docgen.plugins import run_checks

    issues.extend(run_checks(project))
    return issues
