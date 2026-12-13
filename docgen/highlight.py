"""Lazy, optional syntax highlighting shared by DOCX, HTML, and future PPTX renderers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

SyntaxTheme = Literal["light", "dark", "monochrome"]


@dataclass(frozen=True)
class HighlightToken:
    text: str
    color: str | None = None
    bold: bool = False
    italic: bool = False


# Deterministic token styles keyed by Pygments Token string path (e.g. "Token.Keyword").
_THEME_STYLES: dict[SyntaxTheme, dict[str, tuple[str | None, bool, bool]]] = {
    "light": {
        "Token.Comment": ("#6A737D", False, True),
        "Token.Keyword": ("#D73A49", True, False),
        "Token.Keyword.Constant": ("#005CC5", True, False),
        "Token.Keyword.Namespace": ("#D73A49", True, False),
        "Token.Keyword.Type": ("#005CC5", False, False),
        "Token.Operator": ("#D73A49", False, False),
        "Token.Operator.Word": ("#D73A49", True, False),
        "Token.Name.Builtin": ("#005CC5", False, False),
        "Token.Name.Class": ("#6F42C1", True, False),
        "Token.Name.Decorator": ("#6F42C1", False, False),
        "Token.Name.Function": ("#6F42C1", False, False),
        "Token.Name.Tag": ("#22863A", False, False),
        "Token.Name.Attribute": ("#6F42C1", False, False),
        "Token.Literal.String": ("#032F62", False, False),
        "Token.Literal.String.Doc": ("#6A737D", False, True),
        "Token.Literal.Number": ("#005CC5", False, False),
        "Token.Generic.Heading": ("#005CC5", True, False),
        "Token.Generic.Deleted": ("#B31D28", False, False),
        "Token.Generic.Inserted": ("#22863A", False, False),
    },
    "dark": {
        "Token.Comment": ("#8B949E", False, True),
        "Token.Keyword": ("#FF7B72", True, False),
        "Token.Keyword.Constant": ("#79C0FF", True, False),
        "Token.Keyword.Namespace": ("#FF7B72", True, False),
        "Token.Keyword.Type": ("#79C0FF", False, False),
        "Token.Operator": ("#FF7B72", False, False),
        "Token.Operator.Word": ("#FF7B72", True, False),
        "Token.Name.Builtin": ("#79C0FF", False, False),
        "Token.Name.Class": ("#D2A8FF", True, False),
        "Token.Name.Decorator": ("#D2A8FF", False, False),
        "Token.Name.Function": ("#D2A8FF", False, False),
        "Token.Name.Tag": ("#7EE787", False, False),
        "Token.Name.Attribute": ("#79C0FF", False, False),
        "Token.Literal.String": ("#A5D6FF", False, False),
        "Token.Literal.String.Doc": ("#8B949E", False, True),
        "Token.Literal.Number": ("#79C0FF", False, False),
        "Token.Generic.Heading": ("#79C0FF", True, False),
        "Token.Generic.Deleted": ("#FFA198", False, False),
        "Token.Generic.Inserted": ("#7EE787", False, False),
    },
    "monochrome": {
        "Token.Comment": (None, False, True),
        "Token.Keyword": (None, True, False),
        "Token.Operator.Word": (None, True, False),
        "Token.Name.Class": (None, True, False),
        "Token.Literal.String.Doc": (None, False, True),
    },
}

LINE_NUMBER_COLORS: dict[SyntaxTheme, str | None] = {
    "light": "#6E7781",
    "dark": "#8B949E",
    "monochrome": None,
}


def pygments_available() -> bool:
    """Return True if optional Pygments can be imported."""
    try:
        import pygments  # noqa: F401
        from pygments.lexers import get_lexer_by_name  # noqa: F401
    except ImportError:
        return False
    return True


def _plain(lines: list[str]) -> list[list[HighlightToken]]:
    return [[HighlightToken(line)] if line else [] for line in lines]


def _resolve_style(token_type, palette: dict[str, tuple[str | None, bool, bool]]) -> tuple[str | None, bool, bool]:
    current = token_type
    while current is not None:
        key = str(current)
        if key in palette:
            return palette[key]
        current = current.parent
    return (None, False, False)


def _merge_line(tokens: list[HighlightToken]) -> list[HighlightToken]:
    merged: list[HighlightToken] = []
    for tok in tokens:
        if not tok.text:
            continue
        if (
            merged
            and merged[-1].color == tok.color
            and merged[-1].bold == tok.bold
            and merged[-1].italic == tok.italic
        ):
            merged[-1] = HighlightToken(
                merged[-1].text + tok.text,
                color=tok.color,
                bold=tok.bold,
                italic=tok.italic,
            )
        else:
            merged.append(tok)
    return merged


def highlight_lines(
    lines: list[str],
    language: str | None,
    *,
    theme: SyntaxTheme = "light",
    enabled: bool = True,
) -> list[list[HighlightToken]]:
    """Lex code lines with Pygments when available, falling back cleanly to plain tokens."""
    if not lines:
        return []
    if not enabled or not language:
        return _plain(lines)
    try:
        from pygments import lex
        from pygments.lexers import get_lexer_by_name
        from pygments.util import ClassNotFound
    except ImportError:
        return _plain(lines)
    try:
        lexer = get_lexer_by_name(language.strip(), stripnl=False, ensurenl=False)
    except ClassNotFound:
        return _plain(lines)

    palette = _THEME_STYLES[theme]
    source = "\n".join(lines)
    result: list[list[HighlightToken]] = [[]]
    for token_type, value in lex(source, lexer):
        if not value:
            continue
        color, bold, italic = _resolve_style(token_type, palette)
        pieces = value.split("\n")
        for idx, piece in enumerate(pieces):
            if idx > 0:
                result.append([])
            if piece:
                result[-1].append(HighlightToken(piece, color=color, bold=bold, italic=italic))

    # Guarantee exact 1:1 line count even if a lexer emits a trailing newline.
    while len(result) > len(lines) and not result[-1]:
        result.pop()
    if len(result) != len(lines):
        return _plain(lines)
    return [_merge_line(row) for row in result]
