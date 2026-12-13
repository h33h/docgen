"""Plan numbering in document order, then validate all forward references."""

import re
from collections import Counter
from dataclasses import dataclass, field

from .citations import iter_citation_text
from .document import (
    CodeBlock,
    ContentSection,
    DocumentConfig,
    DocumentNode,
    DocumentNumbering,
    FigureBlock,
    FormBlock,
    FormulaBlock,
    HeadingBlock,
    NumberedListBlock,
    TableBlock,
)

REF_PATTERN = re.compile(r"\{\{ref:([\w.-]+)\}\}")
_SCOPE_FIELD = {
    "figure": "figures",
    "table": "tables",
    "formula": "formulas",
    "code": "listings",
}


@dataclass
class NumberingPlan:
    """Labels attached to concrete model instances, independent of resource reuse."""

    settings: DocumentNumbering
    numbers: dict[str, str] = field(default_factory=dict)
    _nodes: dict[int, str] = field(default_factory=dict)

    def number(self, node: DocumentNode) -> str | None:
        return self._nodes.get(id(node))

    def heading_prefix(self, node: ContentSection | HeadingBlock) -> str:
        number = self.number(node)
        if not number:
            return ""
        if isinstance(node, ContentSection) and node.role == "appendix":
            return f"{self.settings.appendix_label} {number}".strip()
        if node.level == 1 and self.settings.chapter_prefix:
            return f"{self.settings.chapter_prefix}{number}"
        return number

    def resolve(self, text: str) -> str:
        def lookup(match: re.Match[str]) -> str:
            key = match[1]
            if key not in self.numbers:
                raise ValueError(f"unknown or unnumbered reference: {key}")
            return self.numbers[key]

        result = REF_PATTERN.sub(lookup, text)
        if "{{ref:" in result:
            raise ValueError(f"invalid reference in {text!r}")
        return result

    def caption(self, node: FigureBlock | TableBlock | CodeBlock, default: str | None = None) -> str:
        caption = node.caption if node.caption is not None else default
        number = self.number(node)
        if not number:
            return caption or ""
        if isinstance(node, FigureBlock):
            label = self.settings.figure_label
        elif isinstance(node, TableBlock):
            label = self.settings.table_label
        else:
            label = self.settings.listing_label
        prefix = f"{label} {number}".strip()
        return prefix + self.settings.separator + caption if caption else prefix


def _numbered(node: ContentSection | HeadingBlock, settings: DocumentNumbering) -> bool:
    if node.numbered is not None:
        return node.numbered
    return settings.headings and (
        isinstance(node, HeadingBlock) or node.role in (None, "chapter", "appendix")
    )


def _main_object_counts(config: DocumentConfig) -> Counter:
    """Single-object numbering excludes each appendix's independent sequence."""
    counts = Counter()
    appendix = False
    for section in config.sections:
        if not isinstance(section, ContentSection):
            continue
        if section.level == 1 and section.title:
            appendix = section.role == "appendix" and _numbered(section, config.numbering)
        for block in section.content or []:
            if isinstance(block, HeadingBlock) and block.level == 1:
                if _numbered(block, config.numbering):
                    appendix = False
            elif not appendix:
                counts[block.type] += 1
    return counts


class _Counters:
    def __init__(self, config: DocumentConfig):
        self.settings = config.numbering
        self.totals = _main_object_counts(config) if self.settings.single_global else Counter()
        self.objects: Counter[tuple[str, str]] = Counter()
        self.chapter = 0
        self.appendices = 0
        self.root = ""
        self.levels: list[int] = []

    def heading(self, node: ContentSection | HeadingBlock) -> str | None:
        section = isinstance(node, ContentSection)
        enabled = _numbered(node, self.settings)
        if section and not node.title:
            if node.numbered or (enabled and node.role in ("chapter", "appendix")):
                raise ValueError("numbered section needs a title")
            return None
        if not enabled:
            if section and node.level == 1:
                self.root = ""
                self.levels.clear()
            return None
        if node.level == 1:
            self.levels.clear()
            if section and node.role == "appendix":
                if self.appendices >= len(self.settings.alphabet):
                    raise ValueError("not enough letters in appendix alphabet")
                self.root = self.settings.alphabet[self.appendices]
                self.appendices += 1
            else:
                self.chapter += 1
                self.root = str(self.chapter)
        else:
            depth = node.level - 1
            if not self.root or depth > len(self.levels) + 1:
                raise ValueError(f"numbered heading level {node.level} needs a numbered parent")
            if depth == len(self.levels) + 1:
                self.levels.append(1)
            else:
                del self.levels[depth:]
                self.levels[-1] += 1
        return ".".join([self.root, *map(str, self.levels)])

    def next_number(self, node: DocumentNode) -> str | None:
        if isinstance(node, (ContentSection, HeadingBlock)):
            return self.heading(node)
        if not isinstance(node, (FigureBlock, TableBlock, FormulaBlock, CodeBlock)):
            return None
        scope = getattr(self.settings, _SCOPE_FIELD[node.type])
        if scope == "off":
            return None
        prefix = ""
        if self.root.isalpha():
            prefix = self.root + "."
        elif scope == "chapter" and not (self.settings.single_global and self.totals[node.type] == 1):
            if not self.root:
                kind = "listing" if node.type == "code" else node.type
                raise ValueError(f"{kind} chapter numbering needs a numbered chapter")
            prefix = self.root + "."
        key = (node.type, prefix)
        self.objects[key] += 1
        return f"{prefix}{self.objects[key]}"


def plan_document(config: DocumentConfig) -> NumberingPlan:
    plan = NumberingPlan(config.numbering)
    counters = _Counters(config)
    explicit: set[str] = set()
    implicit: dict[str, list[str]] = {}
    page = config.style_profile.page
    for section in config.sections:
        if section.page is not None:
            page = section.page.layout(config.style_profile.page)
        blocks = section.content if isinstance(section, ContentSection) else []
        for node in (section, *(blocks or [])):
            if isinstance(node, FormBlock):
                node.validate_for(page)
            if isinstance(node, NumberedListBlock):
                lists = config.style_profile.lists
                fmt = node.format if node.format is not None else lists.level_number_format(node.level)
                if fmt == "letter":
                    alphabet = lists.level_letter_alphabet(node.level)
                    if node.start - 1 + len(node.items) > len(alphabet):
                        raise ValueError("not enough letters in list letter_alphabet")
            if node.id:
                if node.id in explicit:
                    raise ValueError(f"duplicate document id: {node.id}")
                explicit.add(node.id)
            number = counters.next_number(node)
            if number is not None:
                plan._nodes[id(node)] = number
                if node.id:
                    plan.numbers[node.id] = number
                elif isinstance(node, (FigureBlock, TableBlock)):
                    implicit.setdefault(node.ref, []).append(number)
    for key, numbers in implicit.items():
        if len(numbers) == 1 and key not in explicit:
            plan.numbers[key] = numbers[0]
    for text in iter_citation_text(config):
        plan.resolve(text)
    return plan
