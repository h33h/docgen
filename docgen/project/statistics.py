"""Populate counts from actual placements and used sources before rendering."""

import re
from docgen.config.document import section_blocks
from collections import Counter

from docgen.config.citations import iter_citation_ids, iter_citation_text
from docgen.config.document import DocumentConfig

_COUNT = re.compile(r"\{\{count:([\w-]+)\}\}")


def expand_counts(config: DocumentConfig) -> DocumentConfig:
    texts = list(iter_citation_text(config))
    if not any("{{count:" in text for text in texts):
        return config

    counts = Counter(
        block.type for section in config.sections for block in section_blocks(section)
    )
    totals = {name + "s": counts[name] for name in ("figure", "table", "formula")}
    totals["references"] = len({key for text in texts for key in iter_citation_ids(text)})
    totals["appendices"] = sum(s.role == "appendix" for s in config.sections)

    def format_count(match):
        if match[1] not in totals:
            raise ValueError(f"unknown document count: {match[1]}")
        return str(totals[match[1]])

    def replace(node):
        if isinstance(node, dict):
            return {k: replace(v) for k, v in node.items()}
        if isinstance(node, list):
            return [replace(v) for v in node]
        if isinstance(node, str):
            result = _COUNT.sub(format_count, node)
            if "{{count:" in result:
                raise ValueError(f"invalid document count: {node}")
            return result
        return node

    checked = DocumentConfig.model_validate(
        {
            **dict(config),
            "footnotes": replace(config.footnotes),
            "sections": [replace(s.model_dump()) for s in config.sections],
            "resources": replace(config.resources.model_dump(exclude_unset=True)),
        }
    )
    return config.model_copy(update={"footnotes":checked.footnotes,"sections": checked.sections, "resources": checked.resources})
