"""Plan code listing fragments shared by Word and the HTML preview."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from itertools import chain, pairwise

from docgen.config.document import CodeBlock
from docgen.config.numbering import NumberingPlan


@dataclass
class CodePart:
    caption: str
    continued: bool
    lines: list[str]
    start_line: int = 1
    raw_lines: list[str] | None = None
    line_number_width: int = 1


def code_parts(block: CodeBlock, plan: NumberingPlan) -> Iterator[CodePart]:
    caption = plan.caption(block)
    continued = f"{plan.settings.listing_continuation_label} {plan.number(block) or ''}".strip() if caption else ""
    raw_lines = block.lines()
    total = len(raw_lines)
    width = len(str(max(1, total)))

    def format_lines(start: int, chunk: list[str]) -> list[str]:
        if not block.line_numbers:
            return chunk
        return [f"{number:>{width}}  {line}" for number, line in enumerate(chunk, start)]

    if not raw_lines:
        yield CodePart(caption=caption, continued=False, lines=[], start_line=1, raw_lines=[], line_number_width=width)
        return
    breaks = block.breaks(total)
    boundaries = chain([0], breaks, [total])
    for first, end in pairwise(boundaries):
        chunk = raw_lines[first:end]
        yield CodePart(
            caption=continued if first else caption,
            continued=bool(first),
            lines=format_lines(first + 1, chunk),
            start_line=first + 1,
            raw_lines=chunk,
            line_number_width=width,
        )
