"""Conservative, explicit source fixes, restricted to plain prose."""

import json
import re

from docgen.io import staged_outputs
from docgen.project.files import read_json

_PROTECTED = re.compile(r"(\\\(.*?\\\)|\{\{.*?\}\}|https?://\S+|`[^`]*`)")
_MEASUREMENT = re.compile(r"(?<![\w.,])(\d+)(?:[.,](\d+))?[ \u00a0]+(?=(?:кг|г|мс|мм|см|км|м|мл|л|пт)\b|%)")


def _quantity(match):
    integer, fraction = match.groups()
    if len(integer) >= 5:
        integer = re.sub(r"(?<=\d)(?=(?:\d{3})+$)", "\u00a0", integer)
    return integer + ("," + fraction if fraction else "") + "\u00a0"


def normalize(text, typography=False):
    parts = _PROTECTED.split(text)
    for i in range(0, len(parts), 2):
        parts[i] = re.sub(r" +([,.;!?])", r"\1", re.sub(" {2,}", " ", parts[i]))
        if typography:
            prose = re.sub(r'"([^"\n]+)"', r"«\1»", parts[i])
            prose = _MEASUREMENT.sub(_quantity, prose)
            parts[i] = prose.replace(" - ", " — ")
    return "".join(parts)


def _fix_blocks(blocks, typography):
    for block in blocks:
        if block.get("type") == "paragraph":
            block["text"] = normalize(block["text"], typography)
        if block.get("type") in ("bullet_list", "numbered_list"):
            block["items"] = [normalize(item, typography) for item in block["items"]]


def fix_spacing(projects, typography=False):
    """Only modify inline content and explicitly referenced JSON arrays."""
    changed = {}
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
            if path.suffix.lower() != ".json":
                continue
            blocks = read_json(path)
            before = json.dumps(blocks)
            _fix_blocks(blocks, typography)
            if json.dumps(blocks) != before:
                changed[path] = blocks
        if json.dumps(data) != original:
            changed[project.source] = data
    with staged_outputs(list(changed)) as paths:
        for path, obj in zip(paths, changed.values()):
            path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return list(changed)
