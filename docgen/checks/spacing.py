"""Conservative, explicit source fixes, restricted to plain prose."""

import json
import re
from pathlib import Path

from docgen.io import staged_outputs
from docgen.project.files import read_json, read_text

_PROTECTED = re.compile(
    r"\\\(.*?\\\)|\{\{(?:[^{}]|\{\{[^{}]*\}\})*\}\}|\[[^\]\n]*\]\([^)\n]*\)|<https?://[^>\s]+>|https?://\S+|(`+).*?\1",
    re.DOTALL,
)
_MEASUREMENT = re.compile(r"(?<![\w.,])(\d+)(?:[.,](\d+))?[ \u00a0]+(?=(?:кг|г|мс|мм|см|км|м|мл|л|пт)\b|%)")
_INITIALS_BEFORE = re.compile(r"(?<![\w\u00a0])([А-ЯЁA-Z]\.)[ ]+([А-ЯЁA-Z]\.)[ ]+([А-ЯЁA-Z][а-яёa-z]+)")
_INITIALS_AFTER = re.compile(r"([А-ЯЁA-Z][а-яёa-z]+)[ ]+([А-ЯЁA-Z]\.)[ ]+([А-ЯЁA-Z]\.)")
_COMPACT_INITIALS_BEFORE = re.compile(r"(?<![\w\u00a0])([А-ЯЁA-Z]\.[А-ЯЁA-Z]\.)[ ]+([А-ЯЁA-Z][а-яёa-z]+)")
_COMPACT_INITIALS_AFTER = re.compile(r"([А-ЯЁA-Z][а-яёa-z]+)[ ]+([А-ЯЁA-Z]\.[А-ЯЁA-Z]\.)")
_COMPOUND_ABBR = re.compile(r"(?<!\w)([Тт]\.)[ ]+(е\.|д\.|п\.)")
_AND_ABBR = re.compile(r"(?<!\w)([Ии])[ ]+(др\.|пр\.|т\.[ \u00a0]+(?:д\.|п\.))")
_LIST_LEAD = re.compile(r"^[ \t]*(?:>[ \t]*)*(?:(?:[-+*]|\d+[.)])[ \t]+)+")
_QUOTE_OR_INDENT_LEAD = re.compile(r"^[ \t]*(?:>[ \t]*)+|^[ \t]+")
_ALERT_LINE = re.compile(r"^(\[!(?:NOTE|TIP|IMPORTANT|WARNING|CAUTION)\])([ \t]+)(.+?)(\r?\n?)$", re.IGNORECASE)
_ALERT_BARE = re.compile(r"^\[!(?:NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]$", re.IGNORECASE)


def _quantity(match):
    integer, fraction = match.groups()
    if len(integer) >= 5:
        integer = re.sub(r"(?<=\d)(?=(?:\d{3})+$)", "\u00a0", integer)
    return integer + ("," + fraction if fraction else "") + "\u00a0"


def _apply_prose_typography(prose: str) -> str:
    prose = _MEASUREMENT.sub(_quantity, prose)
    prose = prose.replace(" - ", " — ")
    # Bind surname + trailing initials first so sentence-ending initials never glue to the next sentence.
    prose = _INITIALS_AFTER.sub("\\1\u00a0\\2\u00a0\\3", prose)
    prose = _COMPACT_INITIALS_AFTER.sub("\\1\u00a0\\2", prose)
    prose = _INITIALS_BEFORE.sub("\\1\u00a0\\2\u00a0\\3", prose)
    prose = _COMPACT_INITIALS_BEFORE.sub("\\1\u00a0\\2", prose)
    prose = _COMPOUND_ABBR.sub("\\1\u00a0\\2", prose)
    prose = _AND_ABBR.sub("\\1\u00a0\\2", prose)
    return prose


def normalize(text, typography=False):
    saved: list[str] = []
    prefix = "\ue004"
    while prefix in text:
        prefix += "\ue004"

    def mask(match):
        token = match[0]
        index = len(saved)
        saved.append(token)
        # Only value-producing placeholders behave like numbers/identifiers; citations & footnotes do not.
        is_value_placeholder = token.startswith("{{") and not token.startswith(("{{cite:", "{{footnote:"))
        tag = "P" if is_value_placeholder else "X"
        return f"{prefix}{tag}{index}\ue005"

    masked = _PROTECTED.sub(mask, text)
    sentinel = re.compile(re.escape(prefix) + r"([PX]\d+)\ue005")
    parts = sentinel.split(masked) if saved else [masked]
    for i in range(0, len(parts), 2):
        prose = re.sub(r" {2,}(?!\n)", " ", parts[i])
        prose = re.sub(r" +([,.;!?])", r"\1", prose)
        if typography:
            prose = _apply_prose_typography(prose)
        parts[i] = prose
    rebuilt = "".join(
        f"{prefix}{part}\ue005" if idx % 2 else part for idx, part in enumerate(parts)
    )
    if typography:
        placeholder = re.escape(prefix) + r"P\d+\ue005"
        rebuilt = re.sub(r'"([^"\n]+)"', r"«\1»", rebuilt)
        rebuilt = re.sub(
            rf"(?<!\w)([Рр]ис\.|[Тт]абл\.)[ ]+(?=(?:\d|[А-ЯЁA-Z]\.\d|{placeholder}))",
            "\\1\u00a0",
            rebuilt,
        )
        rebuilt = re.sub(
            rf"(?<![\w\u00a0])([Сс]\.)[ ]+(?=(?:\d|{placeholder}))",
            "\\1\u00a0",
            rebuilt,
        )
        rebuilt = re.sub(
            rf"((?:\d(?:-х)?|{placeholder}))[ ]+(гг?\.)(?![\w])",
            "\\1\u00a0\\2",
            rebuilt,
        )
        rebuilt = re.sub(
            r"(?<!\u00a0)(?<!\w)(г\.)[ ]+(?=[А-ЯЁ][а-яё]+)",
            "\\1\u00a0",
            rebuilt,
        )
        rebuilt = re.sub(
            rf"([№§])[ ]+(?=(?:\w|{placeholder}))",
            "\\1\u00a0",
            rebuilt,
        )
    if not saved:
        return rebuilt
    return sentinel.sub(lambda m: saved[int(m[1][1:])], rebuilt)


def normalize_markdown(text: str, typography: bool = False) -> str:
    """Normalize only Markdown prose paragraphs and list items, leaving code, math, headings, and tables intact."""
    from markdown_it import MarkdownIt

    parser = MarkdownIt("commonmark", {"html": False}).enable("table")
    lines = text.splitlines(keepends=True)
    if not lines:
        return text
    list_starts: set[int] = set()
    ranges: list[tuple[int, int]] = []
    for token in parser.parse(text):
        if token.type == "list_item_open" and token.map:
            list_starts.add(token.map[0])
        elif token.type == "paragraph_open" and token.map:
            ranges.append((token.map[0], token.map[1]))
    for start, end in ranges:
        chunk_lines = lines[start:end]
        leads: list[str] = []
        bodies: list[str] = []
        alert_mask: list[bool] = []
        for offset, line in enumerate(chunk_lines):
            pattern = _LIST_LEAD if (start + offset) in list_starts else _QUOTE_OR_INDENT_LEAD
            match = pattern.match(line)
            lead = match[0] if match else ""
            body = line[len(lead) :]
            leads.append(lead)
            bodies.append(body)
            alert_mask.append(
                offset == 0 and bool(_ALERT_BARE.fullmatch(body.strip()) or _ALERT_LINE.fullmatch(body))
            )
        if any(alert_mask):
            # Preserve [!NOTE]/[!WARNING] marker, normalize custom alert title and remaining lines.
            title_match = _ALERT_LINE.fullmatch(bodies[0])
            if title_match:
                marker, sep, raw_title, eol = title_match.groups()
                norm_title = normalize(raw_title, typography)
                lines[start] = leads[0] + marker + sep + norm_title + eol
            rest_bodies = bodies[1:]
            if rest_bodies:
                updated_rest = normalize("".join(rest_bodies), typography).splitlines(keepends=True)
                if len(updated_rest) == len(rest_bodies):
                    for offset, (lead, body) in enumerate(zip(leads[1:], updated_rest), start=1):
                        lines[start + offset] = lead + body
            continue
        updated = normalize("".join(bodies), typography)
        updated_lines = updated.splitlines(keepends=True)
        if len(updated_lines) == len(chunk_lines):
            for offset, (lead, body) in enumerate(zip(leads, updated_lines)):
                lines[start + offset] = lead + body
    return "".join(lines)


def _fix_blocks(blocks, typography):
    for block in blocks:
        kind = block.get("type")
        if kind == "paragraph":
            block["text"] = normalize(block["text"], typography)
        elif kind == "blockquote":
            block["text"] = normalize(block["text"], typography)
            if isinstance(block.get("attribution"), str):
                block["attribution"] = normalize(block["attribution"], typography)
        elif kind == "callout":
            if isinstance(block.get("title"), str):
                block["title"] = normalize(block["title"], typography)
            if isinstance(block.get("text"), str):
                block["text"] = normalize(block["text"], typography)
            if isinstance(block.get("content"), list):
                _fix_blocks(block["content"], typography)
        elif kind in ("bullet_list", "numbered_list"):
            block["items"] = [normalize(item, typography) for item in block["items"]]


def fix_spacing(projects, typography=False):
    """Modify inline content, referenced JSON arrays, and referenced Markdown files."""
    changed: dict[Path, str] = {}
    for project in projects:
        if project.config.kind != "document":
            continue
        data = read_json(project.source)
        original = json.dumps(data)
        for section in data.get("sections", []):
            if section.get("type") == "content" and section.get("content"):
                _fix_blocks(section.get("content", []), typography)
        # The loader already resolved project paths, including inherited sections.
        for path in dict.fromkeys(project.origins.values()):
            suffix = path.suffix.lower()
            if suffix == ".json":
                blocks = read_json(path)
                before = json.dumps(blocks)
                _fix_blocks(blocks, typography)
                if json.dumps(blocks) != before:
                    changed[path] = json.dumps(blocks, ensure_ascii=False, indent=2) + "\n"
            elif suffix in {".md", ".markdown"}:
                before = read_text(path)
                after = normalize_markdown(before, typography)
                if after != before:
                    changed[path] = after
        if json.dumps(data) != original:
            changed[project.source] = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    with staged_outputs(list(changed)) as paths:
        for path, content in zip(paths, changed.values()):
            path.write_text(content, encoding="utf-8")
    return list(changed)
