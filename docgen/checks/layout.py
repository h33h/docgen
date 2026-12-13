"""Post-render diagnostics from the actual pages produced by a PDF engine."""

import re

from docgen.config.citations import FOOTNOTE_PATTERN
from docgen.config.document import section_blocks
from docgen.pdf import PdfRenderer, resolve
from docgen.project.markdown import visible_text
from docgen.resources import ResourceRegistry

from . import Issue


def _compact(text):
    """Ignore PDF line breaks, bullet glyphs and discretionary hyphens."""
    return "".join(char for char in text.casefold() if char.isalnum())


def _starts_with_marker(page_text: str, marker: str) -> bool:
    if not marker:
        return False
    if page_text.startswith(marker):
        return True
    # Allow a 1-4 digit header page number preceding the repeated table header.
    return bool(re.match(rf"^\d{{1,4}}{re.escape(marker)}", page_text))


def _table_markers(plan, block, table, citations=None):
    markup = block.effective_markup(table)
    math = block.effective_math(table)
    headers = []
    for cell in table.headers or []:
        cleaned = FOOTNOTE_PATTERN.sub("", cell)
        plain = visible_text(cleaned, markup, math)
        if citations is not None:
            plain = citations.replace(plan.resolve(plain))
        headers.append(plain)
    header = _compact(" ".join(headers))
    col_nums = (
        _compact(" ".join(str(i) for i in range(1, len(table.rows[0]) + 1)))
        if block.number_columns
        else ""
    )
    caption = _compact(plan.caption(block, table.caption))
    label = _compact(plan.settings.table_continuation_label)
    number = _compact(plan.number(block) or "")
    return header, col_nums, caption, label, number


def _slide_issues(config, pages, warn):
    from docgen.config.presentation_layout import slide_regions

    resources = ResourceRegistry(config.resources)
    # Original slides in a base template precede the generated deck.
    slides = pages[-len(config.slides) :]
    if len(slides) != len(config.slides):
        yield warn("page_count", "slides", "Rendered slide count differs from the model")
    for i, (slide, page) in enumerate(zip(config.slides, slides)):
        text = _compact(page)
        for region in slide_regions(config, slide, resources):
            if (
                region.name == "custom"
                or region.role in {"figure", "table", "rule", "logo", "card", "progress_bar", "progress_track"}
                or (region.role == "formula" and region.math == "latex")
            ):
                continue
            if region.role == "code" and region.line_numbers:
                raw_lines = region.value.replace("\r\n", "\n").replace("\r", "\n").splitlines()
                if any(_compact(line) and _compact(line) not in text for line in raw_lines):
                    yield warn(
                        "missing_text", f"slides.{i}.{region.name}", "Cannot find region text in rendered slide"
                    )
                continue
            expected = visible_text(region.value, region.markup)
            if _compact(expected) not in text:
                yield warn(
                    "missing_text", f"slides.{i}.{region.name}", "Cannot find region text in rendered slide"
                )


def _table_issues(pages, plan, block, table, path, warn, citations=None):
    # Only flag a repeated header following an identifiable table fragment.
    # A missing header alone is not reliable evidence of a page break.
    header, col_nums, caption, label, number = _table_markers(plan, block, table, citations)
    if not (header and caption and label):
        return
    start_marker = caption + header
    cont_header = col_nums if (block.repeat_column_numbers and col_nums) else header
    cont_marker = label + number + cont_header
    expected_repeat: str | None = None
    for index, text in enumerate(pages, 1):
        if expected_repeat and _starts_with_marker(text, expected_repeat):
            yield warn(
                "table_continuation", path, f"Page {index}: repeated header without a continuation label"
            )
            continue
        if start_marker in text:
            expected_repeat = header + col_nums if col_nums else header
        elif cont_marker in text:
            expected_repeat = cont_header
        else:
            expected_repeat = None


def layout_issues(project, pages, *, renderer: PdfRenderer | None = None):
    config = project.config

    def warn(code, path, message):
        return Issue(code=code, path=path, source=str(project.source), message=message)

    if config.kind == "presentation":
        yield from _slide_issues(config, pages, warn)
        return
    from docgen.config.numbering import plan_document
    from docgen.project.citations import CitationRegistry

    plan = plan_document(config)
    citations = CitationRegistry.from_document(config)
    yield from page_limits(project, pages)
    yield from text_page_limits(project, renderer)
    min_lines = max((r.headings.min_lines_after for r in config.rules if r.headings), default=3)
    headings = {}
    compact_pages = [_compact(page) for page in pages]
    resources = ResourceRegistry(config.resources)
    for i, section in enumerate(config.sections):
        if section.type == "content" and section.level > 1 and section.title:
            number = plan.number(section)
            resolved = citations.replace(plan.resolve(section.title))
            title = (number + " " if number else "") + resolved
            headings[" ".join(title.split()).casefold()] = f"sections.{i}"
        for j, node in enumerate(section_blocks(section)):
            path = f"sections.{i}.content.{j}"
            if node.type == "table":
                yield from _table_issues(compact_pages, plan, node, resources.table(node.ref), path, warn, citations)
            if node.type == "heading" and node.level > 1:
                number = plan.number(node)
                resolved = citations.replace(plan.resolve(visible_text(node.text, node.markup)))
                title = (number + " " if number else "") + resolved
                headings[" ".join(title.split()).casefold()] = path
    for i, page in enumerate(pages, 1):
        lines = [line.strip() for line in page.splitlines() if line.strip()]
        if lines and lines[-1].isdigit():
            lines.pop()
        if not lines:
            yield warn("empty_page", f"pages.{i}", "No extractable text on page (check figures and breaks)")
        for line in lines[-min_lines:] if min_lines else ():
            title = re.sub(r"\s+", " ", line)
            if title.casefold() in headings:
                yield warn(
                    "short_after_heading",
                    headings[title.casefold()],
                    f"Page {i}: fewer than {min_lines} text lines after {title!r}",
                )


def inspect_layout(projects, *, engine=None):
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from docgen.application import generate

    with TemporaryDirectory(prefix="docgen-layout-") as directory:
        for project in projects:
            path = Path(directory) / project.config.output.name
            renderer = resolve(path.suffix.lower(), engine)
            generate(project, path)
            pages = renderer.convert(path, path.with_suffix(".pdf"))
            yield from layout_issues(project, pages, renderer=renderer)


def _starts_on_new_page(config, prev_section, next_section) -> bool:
    if next_section.page or next_section.page_break_before:
        return True
    if next_section.title:
        level = getattr(next_section, "level", 1)
        style = config.style_profile.styles.resolved(f"heading_{level}")
        if style.page_break_before:
            return True
    prev_blocks = section_blocks(prev_section)
    return bool(prev_blocks and prev_blocks[-1].type == "page_break")


def page_limits(project, pages):
    """Match titles in reading order. Never guess a boundary we cannot locate."""
    from docgen.config.numbering import plan_document
    from docgen.project.citations import CitationRegistry

    config = project.config
    plan = plan_document(config)
    citations = CitationRegistry.from_document(config)
    page_lines = [{" ".join(line.split()).casefold() for line in page.splitlines()} for page in pages]
    starts = {}
    start = 0
    for i, section in enumerate(config.sections):
        if not section.title:
            continue
        prefix = plan.heading_prefix(section) if section.type == "content" else ""
        resolved = citations.replace(plan.resolve(section.title))
        text = f"{prefix} {resolved}" if prefix and section.role != "appendix" else resolved
        search_from = start
        if (
            i
            and config.sections[i - 1].type in {"toc", "list_of_figures", "list_of_tables", "list_of_listings"}
            and _starts_on_new_page(config, config.sections[i - 1], section)
        ):
            search_from = min(start + 1, len(page_lines))
        for index in range(search_from, len(page_lines)):
            if " ".join(text.split()).casefold() in page_lines[index]:
                starts[i] = start = index
                break
    for rule in config.rules:
        for limit in rule.limits:
            if limit.measure != "pages":
                continue
            spans = []
            if limit.role is None:
                spans.append(("pages", len(pages)))
            else:
                for i, section in enumerate(config.sections):
                    if (section.role or section.type) != limit.role:
                        continue
                    size = None
                    if i in starts:
                        next_titled = next(
                            (k for k in range(i + 1, len(config.sections)) if config.sections[k].title),
                            None,
                        )
                        if next_titled is None:
                            size = len(pages) - starts[i]
                        elif next_titled in starts:
                            has_break = any(
                                _starts_on_new_page(config, config.sections[k - 1], config.sections[k])
                                for k in range(i + 1, next_titled + 1)
                            )
                            size = starts[next_titled] - starts[i] + int(not has_break)
                    spans.append((f"sections.{i}", size))
            for path, n in spans:
                if n is None:
                    yield Issue(
                        code="page_boundary",
                        path=path,
                        source=str(project.source),
                        message=f"Cannot locate page boundaries for {limit.role}",
                    )
                elif (limit.minimum is not None and n < limit.minimum) or (
                    limit.maximum is not None and n > limit.maximum
                ):
                    upper = limit.maximum if limit.maximum is not None else "∞"
                    yield Issue(
                        code="limit.pages",
                        path=path,
                        source=str(project.source),
                        severity=limit.severity,
                        message=f"{limit.role or 'Document'}: {n} pages, expected {limit.minimum or 0}–{upper}",
                    )


def text_page_limits(project, renderer=None):
    """Repaginate without visuals, preserving numbering and references from the full model."""
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from docgen.document import DocumentGenerator

    counts = {}
    roles = {section.role or section.type for section in project.config.sections}
    for rule in project.config.rules:
        for limit in rule.limits:
            if limit.measure != "text_pages":
                continue
            excluded = frozenset(roles - {limit.role} if limit.role else limit.exclude_roles)
            if excluded not in counts:
                if roles.issubset(excluded):
                    counts[excluded] = 0
                else:
                    with TemporaryDirectory(prefix="docgen-text-") as directory:
                        doc = Path(directory) / "proof.docx"
                        DocumentGenerator(project, text_only=True, exclude_roles=excluded).generate(doc)
                        renderer = renderer or resolve(".docx")
                        counts[excluded] = len(renderer.convert(doc, doc.with_suffix(".pdf")))
            value = counts[excluded]
            if (limit.minimum is not None and value < limit.minimum) or (
                limit.maximum is not None and value > limit.maximum
            ):
                yield Issue(
                    code="limit.text_pages",
                    severity=limit.severity,
                    source=str(project.source),
                    path=limit.role or "text_pages",
                    message=f"Text pages: {value}, expected "
                    f"{limit.minimum or 0}–{limit.maximum if limit.maximum is not None else '∞'}",
                )
