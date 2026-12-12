"""CommonMark input adapted to ordinary document blocks and local table resources."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from markdown_it import MarkdownIt

_DIRECTIVE = re.compile(r"\{\{(figure|table):([\w.-]+)\}\}")
_PARSER = MarkdownIt("commonmark", {"html": False}).enable("table")


@dataclass(frozen=True)
class InlineSpan:
    text: str
    strong: bool = False
    emphasis: bool = False
    code: bool = False
    href: str | None = None


def _safe_link(value: str) -> str:
    try:
        parts = urlsplit(value)
        if parts.scheme in ("https", "http") and parts.hostname and not parts.username:
            return value
    except ValueError:
        pass
    raise ValueError("Markdown links require absolute HTTP(S) URLs without credentials")


def inline_spans(value: str, markup: str | None) -> list[InlineSpan]:
    """Tokenize only explicitly marked text. Never interpret HTML or fetch a URL."""
    if not markup:
        return [InlineSpan(value)]
    strong = emphasis = 0
    link = None
    spans = []
    for token in _PARSER.parseInline(value)[0].children or []:
        if token.tag == "strong":
            strong += token.nesting
        elif token.tag == "em":
            emphasis += token.nesting
        elif token.type == "link_open":
            link = _safe_link(token.attrGet("href"))
        elif token.type == "link_close":
            link = None
        elif token.type in {"text", "code_inline", "hardbreak", "softbreak"}:
            text = {"softbreak": " ", "hardbreak": "\n"}.get(token.type, token.content)
            if text:
                spans.append(
                    InlineSpan(text, bool(strong), bool(emphasis), token.type == "code_inline", link)
                )
        elif token.type == "image":
            raise ValueError("use a local image resource and {{figure:id}} for Markdown images")
        else:
            raise ValueError(f"unsupported inline Markdown element: {token.type}")
    return spans


def visible_text(value: str, markup: str | None) -> str:
    return "".join(span.text for span in inline_spans(value, markup)) if markup else value


@dataclass
class _List:
    kind: str
    next_number: int
    current: dict | None = None

    def append(self, value: str, level: int, blocks: list[dict]):
        if self.current is None or self.current is not blocks[-1]:
            self.current = {"type": self.kind, "level": level, "items": [], "markup": "markdown"}
            if self.kind == "numbered_list":
                self.current["start"] = self.next_number
            blocks.append(self.current)
        self.current["items"].append(value)
        self.next_number += 1


def _table(tokens, tables: list[dict], section: int, ordinal: int) -> dict:
    key = f"md-{section}-{ordinal}"
    rows = []
    alignments = []
    for token in tokens:
        if token.type == "table_close":
            break
        if token.type == "tr_open":
            rows.append([])
        elif token.type == "th_open":
            style = token.attrGet("style") or "text-align:left"
            alignments.append(style.removeprefix("text-align:"))
        elif token.type == "inline":
            rows[-1].append(visible_text(token.content, "markdown"))
    if len(rows) < 2:
        raise ValueError("Markdown tables require at least one body row")
    tables.append({"id": key, "headers": rows[0], "rows": rows[1:]})
    return {"type": "table", "ref": key, "column_alignments": alignments}


def markdown_blocks(text: str, *, tables: list[dict] | None = None, section: int = 1) -> list[dict]:
    tokens = iter(_PARSER.parse(text))
    blocks = []
    lists: list[_List] = []
    heading = None
    count = 0
    for token in tokens:
        if token.type in {"bullet_list_open", "ordered_list_open"}:
            start = token.attrGet("start")
            lists.append(
                _List(
                    "bullet_list" if token.tag == "ul" else "numbered_list",
                    int(start) if start is not None else 1,
                )
            )
        elif token.type in {"bullet_list_close", "ordered_list_close"}:
            lists.pop()
        elif token.type == "heading_open":
            heading = int(token.tag[1:])
        elif token.type == "heading_close":
            heading = None
        elif token.type == "inline":
            value = token.content.strip()
            if heading:
                blocks.append({"type": "heading", "level": heading, "text": value, "markup": "markdown"})
            elif lists:
                lists[-1].append(value, len(lists) - 1, blocks)
            elif match := _DIRECTIVE.fullmatch(value):
                blocks.append({"type": match[1], "ref": match[2]})
            elif value == "{{page_break}}":
                blocks.append({"type": "page_break"})
            else:
                blocks.append({"type": "paragraph", "text": value, "markup": "markdown"})
        elif token.type == "table_open":
            if tables is None:
                raise ValueError("Markdown tables require a resource collection")
            count += 1
            blocks.append(_table(tokens, tables, section, count))
        elif token.type == "fence" and token.info.strip() in {"math", "latex", "math-unicode"}:
            syntax = "unicode" if token.info.strip() == "math-unicode" else "latex"
            blocks.append({"type": "formula", "format": syntax, "expression": token.content.strip()})
        elif token.type == "hr":
            blocks.append({"type": "page_break"})
        elif token.tag not in {"li", "p"}:
            raise ValueError(f"unsupported Markdown element: {token.type}")
    return blocks
