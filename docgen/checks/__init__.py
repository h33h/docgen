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
from docgen.config.document import DocumentConfig, iter_blocks, section_blocks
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
    blocks = [b for s in sections for b in iter_blocks(section_blocks(s))]
    if limit.block_role:
        blocks = [b for b in blocks if b.role == limit.block_role]
    if limit.measure == "figures":
        return sum(block.type in ("figure", "figure_group") for block in blocks)
    if limit.measure in ("tables", "formulas"):
        return sum(block.type == limit.measure[:-1] for block in blocks)
    if limit.measure == "listings":
        return sum(block.type == "code" for block in blocks)
    texts = []
    for block in blocks:
        if block.type == "paragraph":
            texts.append(FOOTNOTE_PATTERN.sub("", visible_text(block.text, block.markup, block.math)))
        elif block.type == "blockquote":
            texts.append(FOOTNOTE_PATTERN.sub("", visible_text(block.text, block.markup, block.math)))
            if block.attribution:
                texts.append(FOOTNOTE_PATTERN.sub("", visible_text(block.attribution, block.markup, block.math)))
        elif block.type == "callout":
            if block.title:
                texts.append(visible_text(block.title, block.markup))
            if block.text is not None:
                texts.append(FOOTNOTE_PATTERN.sub("", visible_text(block.text, block.markup, block.math)))
        elif block.type in ("bullet_list", "numbered_list"):
            texts.extend(FOOTNOTE_PATTERN.sub("", visible_text(value, block.markup)) for value in block.items)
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


def _rules(
    config,
    rule,
    emit,
    *,
    inherited_tables: frozenset[str] = frozenset(),
    inherited_figures: frozenset[str] = frozenset(),
    inherited_references: frozenset[str] = frozenset(),
):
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

        has_doc_header = isinstance(config, DocumentConfig) and (
            style.header.is_active
            or any(s.page is not None and s.page.resolve_header(style).is_active for s in config.sections)
        )
        has_doc_footer = isinstance(config, DocumentConfig) and (
            style.footer.is_active
            or any(s.page is not None and s.page.resolve_footer(style).is_active for s in config.sections)
        )
        for name, text_style in style.styles:
            if not isinstance(config, DocumentConfig):
                if name == "slide_number" and not style.slide_number.enabled:
                    continue
                if name == "footer" and not style.footer.text:
                    continue
            else:
                if name == "header" and not has_doc_header:
                    continue
                if name == "footer" and not has_doc_footer:
                    continue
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
        if rule.require_slide_notes:
            for i, slide in enumerate(config.slides):
                if not (slide.notes or "").strip():
                    emit(
                        "missing_slide_notes",
                        f"slides.{i}.notes",
                        f"Slide {i + 1} has no speaker notes",
                        "warning",
                    )
        if rule.forbid_unused:
            from docgen.config.presentation_layout import slide_regions

            resources = ResourceRegistry(config.resources)
            used_tables: set[str] = set()
            used_figures: set[str] = set()
            for slide in config.slides:
                for region in slide_regions(config, slide, resources):
                    if region.role == "table":
                        used_tables.add(region.value)
                    elif region.role == "figure":
                        used_figures.add(region.value)
            if "tables" in rule.forbid_unused:
                for i, item in enumerate(config.resources.tables):
                    if item.id not in used_tables and item.id not in inherited_tables:
                        emit("unused_resource", f"resources.tables.{i}", f"Unused table: {item.id}", "error")
            if "figures" in rule.forbid_unused:
                for i, item in enumerate(config.resources.figures):
                    if item.id not in used_figures and item.id not in inherited_figures:
                        emit("unused_resource", f"resources.figures.{i}", f"Unused figure: {item.id}", "error")
        return
    from .structure import structure_checks

    structure_checks(
        config,
        rule,
        emit,
        inherited_tables=inherited_tables,
        inherited_figures=inherited_figures,
        inherited_references=inherited_references,
    )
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
            def _check_mention(block, bpath: str, ordinal: int) -> None:
                if block.type in {"figure", "table"} and (block.id or block.ref) not in refs:
                    emit(
                        "missing_mention",
                        bpath,
                        f"No reference to {block.type} {block.id or block.ref}",
                        "error",
                    )
                elif block.type == "figure_group":
                    sub_names = [sub.id or sub.ref for sub in block.subfigures]
                    group_mentioned = bool(block.id and block.id in refs)
                    sub_mentioned = any(name in refs for name in sub_names)
                    if not group_mentioned and not sub_mentioned:
                        label = block.id or f"#{ordinal + 1}"
                        emit(
                            "missing_mention",
                            bpath,
                            f"No reference to figure group {label}",
                            "error",
                        )
                elif block.type == "code":
                    if config.numbering.listings != "off" and (not block.id or block.id not in refs):
                        label = block.id or f"#{ordinal + 1}"
                        emit(
                            "missing_mention",
                            bpath,
                            f"No reference to listing {label}",
                            "error",
                        )
                elif block.type == "callout" and block.content:
                    for c_idx, child in enumerate(block.content):
                        _check_mention(child, f"{bpath}.content.{c_idx}", c_idx)

            for j, block in enumerate(section_blocks(section)):
                _check_mention(block, f"sections.{i}.content.{j}", j)


def _document(
    config,
    emit,
    typography,
    *,
    inherited_tables: frozenset[str] = frozenset(),
    inherited_figures: frozenset[str] = frozenset(),
    inherited_references: frozenset[str] = frozenset(),
):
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
            elif block.type == "figure_group":
                for sub in block.subfigures:
                    used.add(("figure", sub.ref))
            elif block.type == "form":
                figure_ids = {f.id for f in config.resources.figures}
                for row in block.rows:
                    for cell in row:
                        if cell.image in figure_ids:
                            used.add(("figure", cell.image))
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
            elif block.type == "figure_group":
                total_in = block.width_inches or config.style_profile.figures.width_inches
                if total_in * 2.54 > width + 1e-6:
                    emit("figure_width", here, f"Figure group wider than the {width:g} cm text area")
                cols = min(block.columns, len(block.subfigures))
                cell_in = total_in / cols
                if min_dpi:
                    for sub_index, sub in enumerate(block.subfigures):
                        figure = resources.figure(sub.ref)
                        if figure.type == "image":
                            sub_in = min(sub.width_inches or (cell_in * 0.94), cell_in)
                            with Image.open(figure.path) as pic:
                                dpi = pic.width / sub_in
                            if dpi < min_dpi:
                                emit(
                                    "image_resolution",
                                    f"{here}.subfigures.{sub_index}",
                                    f"Effective {dpi:.0f} dpi is below {min_dpi:g} dpi",
                                )
            def _block_prose(item):
                if item.type == "paragraph":
                    return [item.text]
                if item.type == "blockquote":
                    return [item.text, *([item.attribution] if item.attribution else [])]
                if item.type == "callout":
                    out = [item.title] if item.title else []
                    if item.text is not None:
                        out.append(item.text)
                    elif item.content:
                        for child in item.content:
                            out.extend(_block_prose(child))
                    return out
                if item.type in ("numbered_list", "bullet_list"):
                    return list(item.items)
                return []

            for text in _block_prose(block):
                if re.search(r"\{\{(?!(?:cite|ref|pageref|field|footnote):)[\w.-]+:", text):
                    emit("placeholder", here, "Unresolved placeholder", "error")
                if normalize(text, typography) != text:
                    emit("spacing", here, f"Suggested spacing: {normalize(text, typography)}")
    forbid_unused = {item for rule in config.rules for item in rule.forbid_unused}
    citations = {key for text in iter_citation_text(config) for key in iter_citation_ids(text)}
    seen = set()
    for i, ref in enumerate(config.references):
        if ref.id not in citations and ref.id not in inherited_references and "references" not in forbid_unused:
            emit("unused_reference", f"references.{i}", f"Unused source: {ref.id}")
        key = " ".join(config.bibliography_style.format_entry(ref).casefold().split())
        if key in seen:
            emit("duplicate_reference", f"references.{i}", f"Possible duplicate: {ref.id}")
        seen.add(key)
    inherited_by_key = {"figure": inherited_figures, "table": inherited_tables}
    for key in ("figure", "table"):
        if key + "s" in forbid_unused:
            continue
        for i, item in enumerate(getattr(config.resources, key + "s")):
            if (key, item.id) not in used and item.id not in inherited_by_key[key]:
                emit("unused_resource", f"resources.{key}s.{i}", f"Unused {key}: {item.id}")


def check(project: LoadedProject, *, typography=False) -> list[Issue]:
    issues = []

    def emit(code, path, message, severity="warning"):
        match = re.match(r"sections\.(\d+)\.content", path)
        source = project.origins.get(int(match[1]), project.source) if match else project.source
        issues.append(Issue(code=code, source=str(source), path=path, message=message, severity=severity))

    config = project.config
    inherited = {
        "inherited_tables": project.inherited_tables,
        "inherited_figures": project.inherited_figures,
        "inherited_references": project.inherited_references,
    }
    if isinstance(config, DocumentConfig):
        _document(config, emit, typography, **inherited)
    else:
        for path, message in presentation_warnings(config):
            emit("slide_layout", path, message)
    for rule in config.rules:
        _rules(config, rule, emit, **inherited)
    from docgen.plugins import run_checks

    issues.extend(run_checks(project))
    return issues
