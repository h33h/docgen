"""Populate counts from actual placements and used sources before rendering."""

import re
from collections import Counter
from collections.abc import Sequence

from docgen.config.citations import iter_citation_ids, iter_citation_text
from docgen.config.document import DocumentConfig, iter_blocks, section_blocks

_COUNT = re.compile(r"\{\{count:([\w-]+)(?:\|([^{}]*))?\}\}")


def format_plural(count: int, forms: Sequence[str]) -> str:
    """Format a non-negative integer with 2 (en) or 3 (ru/be/uk) plural noun forms."""
    cleaned = [form.strip() for form in forms]
    if len(cleaned) not in (2, 3) or not all(cleaned):
        raise ValueError("plural modifier requires 2 or 3 non-empty forms")
    n = abs(count)
    if len(cleaned) == 2:
        word = cleaned[0] if n == 1 else cleaned[1]
    else:
        mod100 = n % 100
        mod10 = n % 10
        if 11 <= mod100 <= 14:
            word = cleaned[2]
        elif mod10 == 1:
            word = cleaned[0]
        elif 2 <= mod10 <= 4:
            word = cleaned[1]
        else:
            word = cleaned[2]
    return f"{count} {word}"


def _caption_texts(config: DocumentConfig):
    for item in (*config.resources.tables, *config.resources.figures):
        if item.caption:
            yield item.caption


def expand_counts(config: DocumentConfig) -> DocumentConfig:
    texts = list(iter_citation_text(config))
    candidates = [*texts, *config.footnotes.values(), *_caption_texts(config)]
    if not any("{{count:" in text for text in candidates):
        return config

    counts = Counter(
        block.type for section in config.sections for block in iter_blocks(section_blocks(section))
    )
    totals = {name + "s": counts[name] for name in ("figure", "table", "formula")}
    totals["figures"] += counts["figure_group"]
    totals["listings"] = counts["code"]
    totals["references"] = len({key for text in texts for key in iter_citation_ids(text)})
    totals["appendices"] = sum(s.role == "appendix" for s in config.sections)

    def format_count(match):
        name, modifier = match[1], match[2]
        if name not in totals:
            raise ValueError(f"unknown document count: {name}")
        value = totals[name]
        if modifier is None:
            return str(value)
        if not modifier.startswith("plural:"):
            raise ValueError(f"unsupported count modifier in {match[0]}")
        forms = modifier.removeprefix("plural:").split(",")
        try:
            return format_plural(value, forms)
        except ValueError as error:
            raise ValueError(f"{error} in {match[0]}") from error

    def replace(node):
        if isinstance(node, dict):
            if node.get("type") == "code":
                return {k: (v if k == "code" else replace(v)) for k, v in node.items()}
            return {k: replace(v) for k, v in node.items()}
        if isinstance(node, list):
            return [replace(v) for v in node]
        if isinstance(node, str):
            result = _COUNT.sub(format_count, node)
            if "{{count:" in result:
                raise ValueError(f"invalid document count: {node}")
            return result
        return node

    def replace_tables(items):
        def replace_cell(node):
            if isinstance(node, list):
                return [replace_cell(v) for v in node]
            if isinstance(node, str) and "{{count:" in node:
                def maybe_format(match):
                    if match[1] not in totals:
                        return match[0]
                    return format_count(match)

                return _COUNT.sub(maybe_format, node)
            return node

        result = []
        for item in items:
            dumped = item.model_dump(by_alias=True, exclude_unset=True)
            if isinstance(dumped.get("caption"), str):
                dumped["caption"] = replace(dumped["caption"])
            if isinstance(dumped.get("headers"), list):
                dumped["headers"] = replace_cell(dumped["headers"])
            if isinstance(dumped.get("rows"), list):
                dumped["rows"] = replace_cell(dumped["rows"])
            result.append(dumped)
        return result

    def replace_figures(items):
        result = []
        for item in items:
            dumped = item.model_dump(by_alias=True, exclude_unset=True)
            if isinstance(dumped.get("caption"), str):
                dumped["caption"] = replace(dumped["caption"])
            result.append(dumped)
        return result

    checked = DocumentConfig.model_validate(
        {
            **dict(config),
            "footnotes": replace(config.footnotes),
            "sections": [replace(s.model_dump()) for s in config.sections],
            "resources": {
                "tables": replace_tables(config.resources.tables),
                "figures": replace_figures(config.resources.figures),
            },
        }
    )
    return config.model_copy(
        update={"footnotes": checked.footnotes, "sections": checked.sections, "resources": checked.resources}
    )
