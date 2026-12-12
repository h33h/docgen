"""Post-render diagnostics from the actual pages produced by a PDF engine."""

import re

from docgen.config.document import section_blocks
from docgen.pdf import PdfRenderer, resolve
from docgen.project.markdown import visible_text
from docgen.resources import ResourceRegistry

from . import Issue


def _compact(text):
    """Ignore PDF line breaks, bullet glyphs and discretionary hyphens."""
    return "".join(char for char in text.casefold() if char.isalnum())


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
            if region.name == "custom" or region.role in {"figure", "table", "rule"}:
                continue
            if _compact(region.value) not in text:
                yield warn(
                    "missing_text", f"slides.{i}.{region.name}", "Cannot find region text in rendered slide"
                )


def _table_issues(pages, plan, block, table, path, warn):
    # Only flag a repeated header following an identifiable table fragment.
    # A missing header alone is not reliable evidence of a page break.
    header = _compact(" ".join(table.headers or []))
    caption = _compact(plan.caption(block, table.caption))
    label = _compact(plan.settings.table_continuation_label)
    if not (header and caption and label):
        return
    in_table = False
    for index, text in enumerate(pages, 1):
        if in_table and text.lstrip("0123456789").startswith(header):
            yield warn(
                "table_continuation", path, f"Page {index}: repeated header without a continuation label"
            )
            continue
        in_table = caption + header in text or label + _compact(plan.number(block) or "") + header in text


def layout_issues(project, pages, *, renderer: PdfRenderer | None = None):
    config = project.config

    def warn(code, path, message):
        return Issue(code=code, path=path, source=str(project.source), message=message)

    if config.kind == "presentation":
        yield from _slide_issues(config, pages, warn)
        return
    from docgen.config.numbering import plan_document

    plan = plan_document(config)
    yield from page_limits(project, pages)
    yield from text_page_limits(project, renderer)
    min_lines = max((r.headings.min_lines_after for r in config.rules if r.headings), default=3)
    headings = {}
    compact_pages = [_compact(page) for page in pages]
    resources = ResourceRegistry(config.resources)
    for i, section in enumerate(config.sections):
        if section.type == "content" and section.level > 1 and section.title:
            number = plan.number(section)
            title = (number + " " if number else "") + section.title
            headings[" ".join(title.split())] = f"sections.{i}"
        for j, node in enumerate(section_blocks(section)):
            path = f"sections.{i}.content.{j}"
            if node.type == "table":
                yield from _table_issues(compact_pages, plan, node, resources.table(node.ref), path, warn)
            if node.type == "heading" and node.level > 1:
                number = plan.number(node)
                title = (number + " " if number else "") + visible_text(node.text, node.markup)
                headings[" ".join(title.split())] = path
    for i, page in enumerate(pages, 1):
        lines = [line.strip() for line in page.splitlines() if line.strip()]
        if lines and lines[-1].isdigit():
            lines.pop()
        if not lines:
            yield warn("empty_page", f"pages.{i}", "No extractable text on page (check figures and breaks)")
        for line in lines[-min_lines:] if min_lines else ():
            title = re.sub(r"\s+", " ", line)
            if title in headings:
                yield warn(
                    "short_after_heading",
                    headings[title],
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


def page_limits(project, pages):
    """Match titles in reading order. Never guess a boundary we cannot locate."""
    from docgen.config.numbering import plan_document

    config = project.config
    plan = plan_document(config)
    page_lines = [{" ".join(line.split()) for line in page.splitlines()} for page in pages]
    starts = {}
    start = 0
    for i, section in enumerate(config.sections):
        if not section.title:
            continue
        label = plan.number(section)
        text = f"{label} {section.title}" if label and section.role != "appendix" else section.title
        for index in range(start, len(page_lines)):
            if " ".join(text.split()) in page_lines[index]:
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
                        if i + 1 == len(config.sections):
                            size = len(pages) - starts[i]
                        elif i + 1 in starts:
                            following = config.sections[i + 1]
                            size = (
                                starts[i + 1]
                                - starts[i]
                                + int(not (following.page or following.page_break_before))
                            )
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
                    yield Issue(
                        code="limit.pages",
                        path=path,
                        source=str(project.source),
                        severity=limit.severity,
                        message=f"{limit.role or 'Document'}: {n} pages, expected {limit.minimum or 0}–{limit.maximum or '∞'}",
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
