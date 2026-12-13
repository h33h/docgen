"""Iterative PDF-guided computation of minimal valid break_before_rows for long tables."""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from docgen.application import find_source, generate, load_targets
from docgen.config.citations import FOOTNOTE_PATTERN
from docgen.config.document import DocumentConfig, TableBlock, section_blocks
from docgen.config.numbering import plan_document
from docgen.config.resources import TableResource
from docgen.interfaces.editing import Collection, _items, json_text, save_candidate
from docgen.pdf import PdfRenderer, resolve
from docgen.project.citations import CitationRegistry
from docgen.project.markdown import visible_text
from docgen.resources import ResourceRegistry

from .layout import _compact, _starts_with_marker, _table_issues, _table_markers


def valid_breaks(table: TableResource) -> list[int]:
    """Return 1-based body row indices where a table may split without cutting a vertical merge."""
    header_offset = int(table.headers is not None)
    forbidden: set[int] = set()
    for merge in table.merges:
        first = merge.row - header_offset
        for row_index in range(max(1, first + 1), first + merge.row_span):
            forbidden.add(row_index)
    return [row_index for row_index in range(1, len(table.rows)) if row_index not in forbidden]


def _first_overflow(
    compact_pages: list[str],
    plan,
    block: TableBlock,
    table: TableResource,
    citations: CitationRegistry,
) -> tuple[int, int] | None:
    """Return (part_index, page_index) for the first unlabeled repeated header of this table."""
    header, col_nums, caption, label, number = _table_markers(plan, block, table, citations)
    if not (header and caption and label):
        return None
    start_marker = caption + header
    cont_header = col_nums if (block.repeat_column_numbers and col_nums) else header
    cont_marker = label + number + cont_header
    part_index = -1
    expected_repeat: str | None = None
    for page_idx, text in enumerate(compact_pages):
        if expected_repeat and _starts_with_marker(text, expected_repeat):
            return part_index, page_idx
        if start_marker in text:
            part_index = 0
            expected_repeat = header + col_nums if col_nums else header
        elif part_index >= 0 and cont_marker in text:
            part_index += 1
            expected_repeat = cont_header
        else:
            expected_repeat = None
    return None


def _strip_repeated_marker(overflow_page: str, marker: str) -> str | None:
    if not marker:
        return None
    if overflow_page.startswith(marker):
        return overflow_page[len(marker) :]
    match = re.match(rf"^\d{{1,4}}{re.escape(marker)}", overflow_page)
    if match:
        return overflow_page[match.end() :]
    return None


def _guess_break_index(
    overflow_page: str,
    marker: str,
    table: TableResource,
    block: TableBlock,
    plan,
    citations: CitationRegistry,
    seg_start: int,
    seg_end: int,
    candidates: list[int],
) -> int | None:
    remainder = _strip_repeated_marker(overflow_page, marker)
    if not remainder:
        return None
    markup = block.effective_markup(table)
    math = block.effective_math(table)
    for row_idx in range(seg_start + 1, seg_end):
        cells = [
            citations.replace(plan.resolve(visible_text(FOOTNOTE_PATTERN.sub("", cell), markup, math)))
            for cell in table.rows[row_idx]
        ]
        row_compact = _compact(" ".join(cells))
        if row_compact and remainder.startswith(row_compact):
            best = None
            for idx, cand in enumerate(candidates):
                if cand <= row_idx:
                    best = idx
                else:
                    break
            return best
    return None


def _with_table_breaks(project, section_idx: int, block_idx: int, breaks: list[int]):
    config = project.config
    section = config.sections[section_idx]
    blocks = list(section.content)
    old_block = blocks[block_idx]
    new_block = old_block.model_copy(update={"rows_per_page": None, "break_before_rows": list(breaks)})
    blocks[block_idx] = new_block
    sections = list(config.sections)
    sections[section_idx] = section.model_copy(update={"content": blocks})
    return replace(project, config=config.model_copy(update={"sections": sections}))


def _render_compact_pages(project, renderer: PdfRenderer, directory: Path) -> list[str]:
    doc_path = directory / project.config.output.name
    pdf_path = doc_path.with_suffix(".pdf")
    generate(project, doc_path)
    return [_compact(page) for page in renderer.convert(doc_path, pdf_path)]


def _solve_table(
    project,
    section_idx: int,
    block_idx: int,
    renderer: PdfRenderer,
    directory: Path,
    initial_pages: list[str] | None = None,
) -> list[int] | None:
    config = project.config
    block = config.sections[section_idx].content[block_idx]
    table = ResourceRegistry(config.resources).table(block.ref)
    allowed = valid_breaks(table)
    if not allowed:
        return None

    plan = plan_document(config)
    citations = CitationRegistry.from_document(config)
    header, col_nums, _, _, _ = _table_markers(plan, block, table, citations)
    part0_marker = header + col_nums if col_nums else header
    cont_marker_header = col_nums if (block.repeat_column_numbers and col_nums) else header

    cache: dict[tuple[int, ...], tuple[tuple[int, int] | None, list[str]]] = {}
    has_existing_breaks = bool(block.rows_per_page or block.break_before_rows)

    def evaluate(breaks: list[int]) -> tuple[tuple[int, int] | None, list[str]]:
        key = tuple(breaks)
        if key in cache:
            return cache[key]
        if key == () and not has_existing_breaks and initial_pages is not None:
            pages = initial_pages
            probe_block = block
            probe_plan = plan
        else:
            candidate_project = _with_table_breaks(project, section_idx, block_idx, breaks)
            pages = _render_compact_pages(candidate_project, renderer, directory)
            probe_block = candidate_project.config.sections[section_idx].content[block_idx]
            probe_plan = plan_document(candidate_project.config)
        result = _first_overflow(pages, probe_plan, probe_block, table, citations)
        cache[key] = (result, pages)
        return result, pages

    breaks: list[int] = []
    for _ in range(len(allowed)):
        overflow, pages = evaluate(breaks)
        if overflow is None:
            return breaks
        part_idx, overflow_page_idx = overflow
        if part_idx < 0 or part_idx > len(breaks):
            return breaks or None
        seg_start = breaks[part_idx - 1] if part_idx > 0 else 0
        seg_end = breaks[part_idx] if part_idx < len(breaks) else len(table.rows)
        candidates = [b for b in allowed if seg_start < b < seg_end]
        if not candidates:
            return breaks or None

        def fits(cand: int) -> bool:
            trial = sorted([*breaks, cand])
            res, _ = evaluate(trial)
            return res is None or res[0] > part_idx

        lo, hi = 0, len(candidates) - 1
        best: int | None = None
        guess_marker = part0_marker if part_idx == 0 else cont_marker_header
        guess = _guess_break_index(
            pages[overflow_page_idx], guess_marker, table, block, plan, citations, seg_start, seg_end, candidates
        )
        if guess is not None and 0 <= guess <= hi:
            if fits(candidates[guess]):
                best = guess
                lo = guess + 1
            else:
                hi = guess - 1

        while lo <= hi:
            mid = lo if best is not None and lo == best + 1 else (lo + hi) // 2
            if fits(candidates[mid]):
                best = mid
                lo = mid + 1
            else:
                hi = mid - 1

        if best is None:
            return breaks or None
        breaks = sorted([*breaks, candidates[best]])

    return breaks or None


def fix_tables(
    source: Path,
    projects,
    *,
    engine: str | None = None,
    only: str | None = None,
    tool: str | None = None,
    options=None,
) -> list[Path]:
    """Find overflowing tables via PDF inspection and atomically write minimal break_before_rows."""
    manifest = find_source(source, only or tool)
    updated_files: list[Path] = []
    for project in projects:
        if not isinstance(project.config, DocumentConfig):
            continue
        renderer = resolve(".docx", engine)
        current = project
        with TemporaryDirectory(prefix="docgen-fix-tables-") as directory:
            temp = Path(directory)
            compact_pages = _render_compact_pages(current, renderer, temp)
            table_coords: list[tuple[int, int]] = []
            plan = plan_document(current.config)
            citations = CitationRegistry.from_document(current.config)
            resources = ResourceRegistry(current.config.resources)
            for s_idx, section in enumerate(current.config.sections):
                for b_idx, block in enumerate(section_blocks(section)):
                    if block.type != "table":
                        continue
                    issues = list(
                        _table_issues(
                            compact_pages,
                            plan,
                            block,
                            resources.table(block.ref),
                            f"sections.{s_idx}.content.{b_idx}",
                            lambda c, p, m: (c, p, m),
                            citations,
                        )
                    )
                    if issues:
                        table_coords.append((s_idx, b_idx))

            for idx, (s_idx, b_idx) in enumerate(table_coords):
                raw_s_idx = current.section_index_map.get(s_idx, s_idx)
                raw_b_idx = current.block_index_map.get((s_idx, b_idx), b_idx)
                collection = Collection.open(
                    manifest, "blocks", current.target_name, raw_s_idx, tool=tool
                )
                if collection.markdown:
                    continue
                initial = compact_pages if idx == 0 else _render_compact_pages(current, renderer, temp)
                # Re-check whether this table still overflows after earlier table fixes.
                cur_block = current.config.sections[s_idx].content[b_idx]
                cur_table = ResourceRegistry(current.config.resources).table(cur_block.ref)
                cur_plan = plan_document(current.config)
                cur_citations = CitationRegistry.from_document(current.config)
                if _first_overflow(initial, cur_plan, cur_block, cur_table, cur_citations) is None:
                    continue
                breaks = _solve_table(current, s_idx, b_idx, renderer, temp, initial_pages=initial)
                if not breaks:
                    continue
                raw = json.loads(collection.original)
                items = _items(raw, collection.keys)
                if not (0 <= raw_b_idx < len(items)) or not isinstance(items[raw_b_idx], dict):
                    continue
                if items[raw_b_idx].get("type") != "table":
                    continue
                block_dict = dict(items[raw_b_idx])
                block_dict.pop("rows_per_page", None)
                block_dict["break_before_rows"] = breaks
                items[raw_b_idx] = block_dict
                save_candidate(manifest, tool, collection.path, collection.original, json_text(raw))
                if collection.path not in updated_files:
                    updated_files.append(collection.path)
                current = load_targets(manifest, current.target_name, tool=tool, options=options)[0]
    return updated_files
