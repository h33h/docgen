"""Plan the editable table fragments shared by Word and the HTML preview."""

from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import chain, pairwise

from docgen.config.citations import FOOTNOTE_PATTERN
from docgen.config.document import TableBlock
from docgen.config.numbering import NumberingPlan
from docgen.config.resources import TableMerge, TableResource


@dataclass
class TablePart:
    caption: str
    continued: bool
    rows: list[list[str]]
    merges: list[TableMerge]
    header_rows: int = 0
    column_number_row: int | None = None


def table_parts(block: TableBlock, resource: TableResource, plan: NumberingPlan) -> Iterator[TablePart]:
    caption = plan.caption(block, resource.caption)
    continued = f"{plan.settings.table_continuation_label} {plan.number(block) or ''}".strip()
    breaks = block.breaks(len(resource.rows))
    headers = [resource.headers] if resource.headers else []
    column_numbers = (
        [[str(index) for index in range(1, len(resource.rows[0]) + 1)]] if block.number_columns else []
    )
    header_merges: list[TableMerge] = []
    body_merges: dict[int, list[tuple[TableMerge, int]]] = defaultdict(list)
    for merge in resource.merges:
        body_row = merge.row - len(headers)
        if body_row < 0:
            header_merges.append(merge)
            continue
        part = bisect_right(breaks, body_row)
        offset = breaks[part - 1] if part else 0
        body_merges[part].append((merge, body_row - offset))

    boundaries = chain([0], breaks, [len(resource.rows)])
    for index, (first, end) in enumerate(pairwise(boundaries)):
        is_continued = bool(first)
        if is_continued and block.repeat_column_numbers:
            prefix = column_numbers
            part_header_merges: list[TableMerge] = []
            col_num_row = 0 if column_numbers else None
        else:
            part_headers = (
                [[FOOTNOTE_PATTERN.sub("", cell) for cell in row] for row in headers]
                if is_continued
                else headers
            )
            prefix = part_headers + column_numbers
            part_header_merges = header_merges
            col_num_row = len(part_headers) if column_numbers else None
        shifted_body = [
            merge.model_copy(update={"row": len(prefix) + rel_row})
            for merge, rel_row in body_merges[index]
        ]
        yield TablePart(
            caption=continued if is_continued else caption,
            continued=is_continued,
            rows=prefix + resource.rows[first:end],
            merges=part_header_merges + shifted_body,
            header_rows=len(prefix),
            column_number_row=col_num_row,
        )
