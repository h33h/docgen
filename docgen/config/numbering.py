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
    FigureGroupBlock,
    FormBlock,
    FormulaBlock,
    HeadingBlock,
    NumberedListBlock,
    TableBlock,
    iter_blocks,
)

REF_PATTERN = re.compile(r"\{\{ref:([\w.-]+)\}\}")
PAGEREF_PATTERN = re.compile(r"\{\{pageref:([\w.-]+)\}\}")
_SCOPE_FIELD = {
    "figure": "figures",
    "figure_group": "figures",
    "table": "tables",
    "formula": "formulas",
    "code": "listings",
}
_COUNTER_KIND = {
    "figure": "figure",
    "figure_group": "figure",
    "table": "table",
    "formula": "formula",
    "code": "code",
}


@dataclass
class NumberingPlan:
    """Labels attached to concrete model instances, independent of resource reuse."""

    settings: DocumentNumbering
    numbers: dict[str, str] = field(default_factory=dict)
    targets: dict[str, str] = field(default_factory=dict)
    html_anchors: dict[str, str] = field(default_factory=dict)
    explicit_ids: set[str] = field(default_factory=set)
    _nodes: dict[int, str] = field(default_factory=dict)

    def number(self, node: DocumentNode) -> str | None:
        return self._nodes.get(id(node))

    def bookmark_name(self, key: str) -> str:
        if key not in self.targets:
            raise ValueError(f"unknown page reference: {key}")
        return self.targets[key]

    def html_anchor(self, key: str) -> str:
        if key not in self.html_anchors:
            raise ValueError(f"unknown page reference: {key}")
        return self.html_anchors[key]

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

    def validate_pagerefs(self, text: str) -> None:
        if "{{pageref:" not in text:
            return

        def check_target(match: re.Match[str]) -> str:
            key = match[1]
            if key not in self.targets:
                raise ValueError(f"unknown page reference: {key}")
            return ""

        remainder = PAGEREF_PATTERN.sub(check_target, text)
        if "{{pageref:" in remainder:
            raise ValueError(f"invalid page reference in {text!r}")

    def strip_pagerefs(self, text: str, placeholder: str = "…") -> str:
        if "{{pageref:" not in text:
            return text
        self.validate_pagerefs(text)
        return PAGEREF_PATTERN.sub(placeholder, text)

    def caption(self, node: FigureBlock | FigureGroupBlock | TableBlock | CodeBlock, default: str | None = None) -> str:
        caption = node.caption if node.caption is not None else default
        number = self.number(node)
        if not number:
            return caption or ""
        if isinstance(node, (FigureBlock, FigureGroupBlock)):
            label = self.settings.figure_label
        elif isinstance(node, TableBlock):
            label = self.settings.table_label
        else:
            label = self.settings.listing_label
        prefix = f"{label} {number}".strip()
        return prefix + self.settings.separator + caption if caption else prefix

    def subfigure_letter(self, block: FigureGroupBlock, index: int) -> str:
        alphabet = block.alphabet or self.settings.subfigure_alphabet
        return alphabet[index]

    def subfigure_caption(self, block: FigureGroupBlock, index: int, default: str | None = None) -> str:
        sub = block.subfigures[index]
        letter = self.subfigure_letter(block, index)
        text = sub.caption if sub.caption is not None else default
        suffix = self.settings.subfigure_label_suffix
        return f"{letter}{suffix} {text}".strip() if text else f"{letter}{suffix}"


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
        for block in iter_blocks(section.content or []):
            if isinstance(block, HeadingBlock) and block.level == 1:
                if _numbered(block, config.numbering):
                    appendix = False
            elif not appendix:
                counts[_COUNTER_KIND.get(block.type, block.type)] += 1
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
        if not isinstance(node, (FigureBlock, FigureGroupBlock, TableBlock, FormulaBlock, CodeBlock)):
            return None
        scope = getattr(self.settings, _SCOPE_FIELD[node.type])
        if scope == "off":
            return None
        kind_key = _COUNTER_KIND[node.type]
        prefix = ""
        if self.root.isalpha():
            prefix = self.root + "."
        elif scope == "chapter" and not (self.settings.single_global and self.totals[kind_key] == 1):
            if not self.root:
                kind = "listing" if node.type == "code" else kind_key
                raise ValueError(f"{kind} chapter numbering needs a numbered chapter")
            prefix = self.root + "."
        key = (kind_key, prefix)
        self.objects[key] += 1
        return f"{prefix}{self.objects[key]}"


def plan_document(config: DocumentConfig) -> NumberingPlan:
    plan = NumberingPlan(config.numbering)
    counters = _Counters(config)
    explicit: set[str] = set()
    implicit: dict[str, list[str]] = {}
    implicit_target_counts: Counter[str] = Counter()
    ordered_targets: list[str] = []
    page = config.style_profile.page
    for section in config.sections:
        if section.page is not None:
            page = section.page.layout(config.style_profile.page)
        blocks = iter_blocks(section.content or []) if isinstance(section, ContentSection) else []
        for node in (section, *blocks):
            if isinstance(node, FormBlock):
                node.validate_for(page)
            if isinstance(node, NumberedListBlock):
                lists = config.style_profile.lists
                fmt = node.format if node.format is not None else lists.level_number_format(node.level)
                if fmt == "letter":
                    alphabet = lists.level_letter_alphabet(node.level)
                    if node.start - 1 + len(node.items) > len(alphabet):
                        raise ValueError("not enough letters in list letter_alphabet")
            if isinstance(node, FigureGroupBlock):
                alphabet = node.alphabet or config.numbering.subfigure_alphabet
                if len(node.subfigures) > len(alphabet):
                    raise ValueError("not enough letters in subfigure alphabet")
            if node.id:
                if node.id in explicit:
                    raise ValueError(f"duplicate document id: {node.id}")
                explicit.add(node.id)
                ordered_targets.append(node.id)
            elif isinstance(node, (FigureBlock, TableBlock)):
                implicit_target_counts[node.ref] += 1
            number = counters.next_number(node)
            if number is not None:
                plan._nodes[id(node)] = number
                if node.id:
                    plan.numbers[node.id] = number
                elif isinstance(node, (FigureBlock, TableBlock)):
                    implicit.setdefault(node.ref, []).append(number)
            if isinstance(node, FigureGroupBlock):
                alphabet = node.alphabet or config.numbering.subfigure_alphabet
                sep = config.numbering.subfigure_ref_separator
                for sub_index, sub in enumerate(node.subfigures):
                    if sub.id:
                        if sub.id in explicit:
                            raise ValueError(f"duplicate document id: {sub.id}")
                        explicit.add(sub.id)
                        ordered_targets.append(sub.id)
                    else:
                        implicit_target_counts[sub.ref] += 1
                    if number is not None:
                        sub_number = f"{number}{sep}{alphabet[sub_index]}"
                        if sub.id:
                            plan.numbers[sub.id] = sub_number
                        else:
                            implicit.setdefault(sub.ref, []).append(sub_number)
    for key, numbers in implicit.items():
        if len(numbers) == 1 and key not in explicit:
            plan.numbers[key] = numbers[0]
    for key, count in implicit_target_counts.items():
        if count == 1 and key not in explicit:
            ordered_targets.append(key)
    plan.explicit_ids.update(explicit)
    for idx, key in enumerate(ordered_targets, start=1):
        plan.targets[key] = f"_DocgenRef{idx}"
        plan.html_anchors[key] = f"doc-ref-{idx}"
    for text in iter_citation_text(config):
        plan.resolve(text)
        plan.validate_pagerefs(text)
    return plan
