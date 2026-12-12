"""Plan the editable table fragments shared by Word and the HTML preview."""

from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import chain, pairwise

from docgen.config.document import TableBlock
from docgen.config.numbering import NumberingPlan
from docgen.config.resources import TableMerge, TableResource


@dataclass
class TablePart:
    caption: str
    continued: bool
    rows: list[list[str]]
    merges: list[TableMerge]


def table_parts(block: TableBlock, resource: TableResource, plan: NumberingPlan) -> Iterator[TablePart]:
    caption = plan.caption(block, resource.caption)
    continued = f"{plan.settings.table_continuation_label} {plan.number(block) or ''}".strip()
    breaks = block.breaks(len(resource.rows))
    headers = [resource.headers] if resource.headers else []
    repeated = []
    by_part = defaultdict(list)
    for merge in resource.merges:
        body_row = merge.row - len(headers)
        if body_row < 0:
            repeated.append(merge)
            continue
        part = bisect_right(breaks, body_row)
        offset = breaks[part - 1] if part else 0
        by_part[part].append(merge.model_copy(update={"row": merge.row - offset}))

    boundaries = chain([0], breaks, [len(resource.rows)])
    for index, (first, end) in enumerate(pairwise(boundaries)):
        yield TablePart(
            caption=continued if first else caption,
            continued=bool(first),
            rows=headers + resource.rows[first:end],
            merges=repeated + by_part[index],
        )
