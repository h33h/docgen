"""Semantic checks on author-assigned roles, independent of document subject."""

import re

from docgen.config.citations import (
    iter_citation_ids,
    iter_citation_text,
    note_fragments,
    used_footnote_ids,
)
from docgen.config.document import GlossarySection, iter_blocks, section_blocks
from docgen.config.numbering import PAGEREF_PATTERN, REF_PATTERN
from docgen.config.rules import ListPunctuationRules
from docgen.project.markdown import inline_spans, paragraph_inline_chunks, visible_text

_INLINE_TAG = re.compile(r"\{\{(?:cite|ref|pageref|footnote|field):[^{}]*\}\}")
_LEADING_PUNCT = ' \t«"\'([—–-'
_URL = re.compile(r"https?://\S+")
_ABBR = re.compile(r"(?<![A-Za-zА-Яа-яЁё0-9_])([A-ZА-ЯЁ]{2,})(?![A-Za-zА-Яа-яЁё0-9_])")
# Only skip unambiguous multi-char Roman numerals (avoid tech acronyms like CI, CD, ML, DL, CV, CLI, MD, DI, DC, MI, XL).
_SAFE_ROMAN = frozenset(
    {
        "II",
        "III",
        "IV",
        "VI",
        "VII",
        "VIII",
        "IX",
        "XI",
        "XII",
        "XIII",
        "XIV",
        "XV",
        "XVI",
        "XVII",
        "XVIII",
        "XIX",
        "XX",
        "XXI",
        "XXII",
        "XXIII",
        "XXIV",
        "XXV",
        "XXX",
    }
)
_STRUCTURAL_CAPS = frozenset(
    {
        "ГЛАВА",
        "РАЗДЕЛ",
        "ПРИЛОЖЕНИЕ",
        "ВВЕДЕНИЕ",
        "ЗАКЛЮЧЕНИЕ",
        "СОДЕРЖАНИЕ",
        "ОГЛАВЛЕНИЕ",
        "РЕФЕРАТ",
        "АННОТАЦИЯ",
        "CHAPTER",
        "SECTION",
        "APPENDIX",
    }
)


def _plain_prose(text: str, markup: str | None = None, math: str | None = None) -> str:
    return _INLINE_TAG.sub("", visible_text(text, markup, math))


def _block_ref_texts(block, footnotes: dict[str, str], tables: dict | None = None):
    if block.type in ("paragraph", "bullet_list", "numbered_list"):
        values = [block.text] if block.type == "paragraph" else block.items
        for value in values:
            for _, fragment in note_fragments(value, footnotes):
                yield fragment
    elif block.type == "blockquote":
        for value in (block.text, *([block.attribution] if block.attribution else [])):
            for _, fragment in note_fragments(value, footnotes):
                yield fragment
    elif block.type == "callout":
        if block.title:
            yield block.title
        if block.text is not None:
            for _, fragment in note_fragments(block.text, footnotes):
                yield fragment
        elif block.content:
            for child in block.content:
                yield from _block_ref_texts(child, footnotes, tables)
    elif block.type == "heading":
        yield block.text
    elif block.type == "form":
        for row in block.rows:
            for cell in row:
                if cell.text:
                    for _, fragment in note_fragments(cell.text, footnotes):
                        yield fragment
    elif block.type == "formula":
        for explanation in block.explanations:
            for _, fragment in note_fragments(explanation, footnotes):
                yield fragment
    elif block.type == "table" and tables is not None and block.ref in tables:
        table = tables[block.ref]
        rows = ([table.headers] if table.headers is not None else []) + table.rows
        for row in rows:
            for cell in row:
                for _, fragment in note_fragments(cell, footnotes):
                    yield fragment
        if block.note:
            for _, fragment in note_fragments(block.note, footnotes):
                yield fragment
    elif block.type in ("figure", "figure_group") and block.note:
        for _, fragment in note_fragments(block.note, footnotes):
            yield fragment


def _find_ref_keys(text: str) -> list[str]:
    return [*REF_PATTERN.findall(text), *PAGEREF_PATTERN.findall(text)]


def referenced_ids(config) -> set[str]:
    """Collect object references from prose, headings, footnotes, forms, tables, formulas, captions, and glossary."""
    refs: set[str] = set()
    tables = {item.id: item for item in config.resources.tables}
    figures = {item.id: item for item in config.resources.figures}
    for section in config.sections:
        if section.title:
            refs.update(_find_ref_keys(section.title))
        if getattr(section, "appendix_status", None):
            refs.update(_find_ref_keys(section.appendix_status))
        if isinstance(section, GlossarySection):
            for entry in section.ordered_entries():
                for _, fragment in note_fragments(entry.definition, config.footnotes):
                    refs.update(_find_ref_keys(fragment))
            continue
        for block in iter_blocks(section_blocks(section)):
            for text in _block_ref_texts(block, config.footnotes, tables):
                refs.update(_find_ref_keys(text))
            if block.type == "table":
                cap = block.caption if block.caption is not None else tables[block.ref].caption
                if cap:
                    refs.update(_find_ref_keys(cap))
            elif block.type == "figure":
                cap = block.caption if block.caption is not None else figures[block.ref].caption
                if cap:
                    refs.update(_find_ref_keys(cap))
            elif block.type == "figure_group":
                if block.caption:
                    refs.update(_find_ref_keys(block.caption))
                for sub in block.subfigures:
                    cap = sub.caption if sub.caption is not None else figures[sub.ref].caption
                    if cap:
                        refs.update(_find_ref_keys(cap))
            elif block.type == "code" and block.caption:
                refs.update(_find_ref_keys(block.caption))
    return refs


def _heading(text, path, rules, emit, markup=None):
    if not rules:
        return
    title = _plain_prose(text, markup).strip()
    if rules.initial_capital and next((c for c in title if c.isalpha()), "").islower():
        emit("heading_case", path, "Start headings with a capital letter", "error")
    if rules.no_final_period and title.endswith("."):
        emit("heading_period", path, "Remove the final period from the heading", "error")


def _list_punctuation(blocks, index, path, rules, emit):
    if not rules:
        return
    cfg = ListPunctuationRules() if rules is True else rules
    block = blocks[index]
    next_block = blocks[index + 1] if index + 1 < len(blocks) else None
    next_is_list = next_block is not None and next_block.type in ("bullet_list", "numbered_list")
    next_level = next_block.level if next_is_list else None
    for item_index, raw in enumerate(block.items):
        item_path = f"{path}.items.{item_index}"
        text = _plain_prose(raw, block.markup).strip()
        if not text:
            continue
        if cfg.lowercase_start:
            trimmed = text.lstrip(_LEADING_PUNCT)
            if trimmed and trimmed[0].isalpha():
                word = ""
                for char in trimmed:
                    if char.isalpha():
                        word += char
                    else:
                        break
                if word[0].isupper() and not (len(word) >= 2 and word.isupper()):
                    emit("list_case", item_path, "Start list items with a lowercase letter", "error")
        is_last = item_index == len(block.items) - 1
        if is_last and next_is_list and next_level > block.level:
            continue
        if not is_last or (next_is_list and next_level < block.level):
            if cfg.item_semicolon and not text.endswith(";"):
                emit("list_punctuation", item_path, "End non-final list items with a semicolon", "error")
        elif cfg.final_period and not text.endswith("."):
            emit("list_punctuation", item_path, "End the final list item with a period", "error")


def _section(section, role, rule, index, seen, emit):
    path = f"sections.{index}"
    if rule.unique and role in seen:
        emit("duplicate_section", path, f"Only one {role} section is allowed", "error")
    if rule.title and not (section.title or "").strip():
        emit("section_title", path, f"{role} requires a title", "error")
    if index and rule.new_page and not (section.page or section.page_break_before):
        emit("new_page", path, f"Start {role} on a new page", "error")
    for key in ("show_number", "start"):
        expected = getattr(rule, key)
        if expected is not None and getattr(section.page, key, None) != expected:
            emit("page_number", f"{path}.page.{key}", f"{role} requires {key}={expected}", "error")
    blocks = section_blocks(section)
    roles = [b.role or b.type for b in blocks]
    for name in rule.required_blocks:
        if name not in roles:
            emit("required_block", path, f"Missing block role {name} in {role}", "error")
    if rule.last_block and (not roles or roles[-1] != rule.last_block):
        emit("last_block", path, f"End {role} with {rule.last_block}", "error")
    for j, (name, block) in enumerate(zip(roles, blocks)):
        if name in rule.uppercase_blocks:
            text = ""
            if block.type == "paragraph":
                text = _plain_prose(block.text, block.markup, block.math)
            elif block.type == "heading":
                text = _plain_prose(block.text, block.markup)
            elif block.type in ("numbered_list", "bullet_list"):
                text = " ".join(_plain_prose(item, block.markup) for item in block.items)
            if not text.strip() or text.upper() != text:
                emit("block_case", f"{path}.content.{j}", f"Use uppercase for {name}", "error")


def _prose_fragments(
    text: str, footnotes: dict[str, str], markup: str | None = None, math: str | None = None
):
    parts: list[str] = []
    notes: list[str] = []
    if math:
        for kind, value, span in paragraph_inline_chunks(text, markup, math):
            if kind == "text" and not (span and span.code):
                for is_note, fragment in note_fragments(value, footnotes):
                    (notes if is_note else parts).append(fragment)
    elif markup:
        for span in inline_spans(text, markup):
            if not span.code:
                for is_note, fragment in note_fragments(span.text, footnotes):
                    (notes if is_note else parts).append(fragment)
    else:
        for is_note, fragment in note_fragments(text, footnotes):
            (notes if is_note else parts).append(fragment)
    main = _URL.sub("", _INLINE_TAG.sub("", "".join(parts)))
    if main:
        yield main
    for note in notes:
        cleaned = _URL.sub("", _INLINE_TAG.sub("", note))
        if cleaned:
            yield cleaned


def _is_expanded_at(text: str, start: int, end: int) -> bool:
    before = text[:start]
    after = text[end:]
    # Pattern 1: "... full phrase (ABBR)" or "... «Quoted Phrase» (далее — ABBR)"
    if re.search(
        r"[a-zа-яё][A-Za-zА-Яа-яЁё0-9\s«»\"'.,-]*\(\s*(?:(?:далее\s*[—–-]\s*|сокр\.?\s*))?$",
        before,
    ):
        if re.match(r"\s*\)", after):
            return True
    # Pattern 2: "ABBR (Full Expansion)"
    if re.match(r"\s*\([^)]*[a-zа-яё]{2,}[^)]*\)", after):
        return True
    # Pattern 3: "ABBR — full expansion" / "ABBR – full expansion"
    if re.match(r"\s+[—–-]\s+[^\n]*[a-zа-яё]{2,}", after):
        return True
    return False


def _abbr_texts(block, footnotes: dict[str, str], tables: dict):
    if block.type == "paragraph":
        yield from _prose_fragments(block.text, footnotes, block.markup, block.math)
    elif block.type == "blockquote":
        yield from _prose_fragments(block.text, footnotes, block.markup, block.math)
        if block.attribution:
            yield from _prose_fragments(block.attribution, footnotes, block.markup, block.math)
    elif block.type == "callout":
        if block.title:
            yield from _prose_fragments(block.title, {}, block.markup)
        if block.text is not None:
            yield from _prose_fragments(block.text, footnotes, block.markup, block.math)
        elif block.content:
            for child in block.content:
                yield from _abbr_texts(child, footnotes, tables)
    elif block.type in ("bullet_list", "numbered_list"):
        for item in block.items:
            yield from _prose_fragments(item, footnotes, block.markup)
    elif block.type == "heading":
        yield from _prose_fragments(block.text, {}, block.markup)
    elif block.type == "formula":
        for explanation in block.explanations:
            yield from _prose_fragments(
                explanation, footnotes, block.explanations_markup, block.explanations_math
            )
    elif block.type == "table" and block.ref in tables:
        table = tables[block.ref]
        markup = block.effective_markup(table)
        math = block.effective_math(table)
        rows = ([table.headers] if table.headers is not None else []) + table.rows
        for row in rows:
            for cell in row:
                yield from _prose_fragments(cell, footnotes, markup, math)
        if block.note:
            yield from _prose_fragments(block.note, footnotes, markup, math)
    elif block.type in ("figure", "figure_group") and block.note:
        yield from _prose_fragments(block.note, footnotes)


def _check_abbreviations(config, rule, emit):
    if not rule.check_abbreviations:
        return
    tables = {item.id: item for item in config.resources.tables}
    known = set(rule.ignore_abbreviations)
    for section in config.sections:
        if isinstance(section, GlossarySection):
            for entry in section.ordered_entries():
                known.add(entry.term.strip())
    compound_known = sorted((term for term in known if not term.isalpha()), key=len, reverse=True)
    compound_pattern = (
        re.compile(
            r"(?<![A-Za-zА-Яа-яЁё0-9_])(?:"
            + "|".join(re.escape(term) for term in compound_known)
            + r")(?![A-Za-zА-Яа-яЁё0-9_])"
        )
        if compound_known
        else None
    )
    seen: set[str] = set()

    def scan(text: str, path: str, *, allow_bare: bool = False) -> None:
        # Skip multi-word all-caps headings/lines without any lowercase letters,
        # but allow bare short abbreviation cells in tables (e.g. "SQL").
        if not any(ch.islower() for ch in text):
            stripped = text.strip()
            if not (allow_bare and _ABBR.fullmatch(stripped) and len(stripped) <= 6):
                return
        cleaned = compound_pattern.sub(lambda m: " " * len(m[0]), text) if compound_pattern else text
        for match in _ABBR.finditer(cleaned):
            abbr = match[1]
            if abbr in known or abbr in seen or abbr in _SAFE_ROMAN or abbr in _STRUCTURAL_CAPS:
                continue
            seen.add(abbr)
            if not _is_expanded_at(text, match.start(1), match.end(1)):
                emit(
                    "undefined_abbreviation",
                    path,
                    f"Abbreviation {abbr!r} is not defined in glossary or expanded at first mention",
                    "error",
                )

    for index, section in enumerate(config.sections):
        if isinstance(section, GlossarySection):
            continue
        if section.title:
            for fragment in _prose_fragments(section.title, {}):
                scan(fragment, f"sections.{index}.title")
        for j, block in enumerate(section_blocks(section)):
            path = f"sections.{index}.content.{j}"
            for text in _abbr_texts(block, config.footnotes, tables):
                scan(text, path, allow_bare=block.type == "table")


def _check_forbid_unused(
    config,
    rule,
    emit,
    *,
    inherited_tables: frozenset[str] = frozenset(),
    inherited_figures: frozenset[str] = frozenset(),
    inherited_references: frozenset[str] = frozenset(),
):
    if not rule.forbid_unused:
        return
    categories = set(rule.forbid_unused)
    if "references" in categories:
        cited = {key for text in iter_citation_text(config) for key in iter_citation_ids(text)}
        for i, ref in enumerate(config.references):
            if ref.id not in cited and ref.id not in inherited_references:
                emit("unused_reference", f"references.{i}", f"Unused source: {ref.id}", "error")
    if "tables" in categories or "figures" in categories:
        used_tables: set[str] = set()
        used_figures: set[str] = set()
        for section in config.sections:
            for block in section_blocks(section):
                if block.type == "table":
                    used_tables.add(block.ref)
                elif block.type == "figure":
                    used_figures.add(block.ref)
                elif block.type == "figure_group":
                    used_figures.update(sub.ref for sub in block.subfigures)
                elif block.type == "form":
                    figure_ids = {f.id for f in config.resources.figures}
                    for row in block.rows:
                        for cell in row:
                            if cell.image in figure_ids:
                                used_figures.add(cell.image)
        if "tables" in categories:
            for i, item in enumerate(config.resources.tables):
                if item.id not in used_tables and item.id not in inherited_tables:
                    emit("unused_resource", f"resources.tables.{i}", f"Unused table: {item.id}", "error")
        if "figures" in categories:
            for i, item in enumerate(config.resources.figures):
                if item.id not in used_figures and item.id not in inherited_figures:
                    emit("unused_resource", f"resources.figures.{i}", f"Unused figure: {item.id}", "error")
    if "footnotes" in categories:
        used_notes = used_footnote_ids(config)
        for key in config.footnotes:
            if key not in used_notes:
                emit("unused_footnote", f"footnotes.{key}", f"Unused footnote: {key}", "error")


def _block_has_content(block) -> bool:
    if block.type == "page_break":
        return False
    if block.type == "paragraph":
        return bool(block.text.strip())
    return True


def structure_checks(
    config,
    rule,
    emit,
    *,
    inherited_tables: frozenset[str] = frozenset(),
    inherited_figures: frozenset[str] = frozenset(),
    inherited_references: frozenset[str] = frozenset(),
):
    seen = set()
    captions = {item.id: item.caption for item in config.resources.figures}
    tables = {item.id: item for item in config.resources.tables}
    mentioned = set()
    mentioned_anywhere = referenced_ids(config) if rule.mentions_before else set()
    level = 0
    heading_stack: list[list] = []
    last_heading: tuple[str, str] | None = None
    min_sub = rule.headings.min_subsections if rule.headings else None
    forbid_consecutive = bool(rule.headings and rule.headings.forbid_consecutive)

    def push_heading(h_level: int, path: str, title: str) -> None:
        if min_sub is None:
            return
        while heading_stack and heading_stack[-1][0] >= h_level:
            _, h_path, h_title, count = heading_stack.pop()
            if 0 < count < min_sub:
                emit(
                    "min_subsections",
                    h_path,
                    f"Heading {h_title!r} has only {count} subsection(s), minimum is {min_sub}",
                    "error",
                )
        if heading_stack:
            heading_stack[-1][3] += 1
        heading_stack.append([h_level, path, title, 0])

    for index, section in enumerate(config.sections):
        role = section.role or section.type
        if requirement := rule.section_rules.get(role):
            _section(section, role, requirement, index, seen, emit)
        seen.add(role)
        if section.title:
            section_level = getattr(section, "level", 1)
            section_title_path = f"sections.{index}.title"
            _heading(section.title, section_title_path, rule.headings, emit)
            if rule.headings and rule.headings.hierarchy and section_level > level + 1:
                emit(
                    "heading_level",
                    section_title_path,
                    f"Heading level jumps from {level} to {section_level}",
                    "error",
                )
            if forbid_consecutive and last_heading is not None:
                emit(
                    "consecutive_headings",
                    section_title_path,
                    f"Consecutive headings without intervening content: {last_heading[1]!r} and {section.title!r}",
                    "error",
                )
            push_heading(section_level, section_title_path, section.title)
            level = section_level
            mentioned.update(_find_ref_keys(section.title))
            last_heading = (section_title_path, section.title) if section.type == "content" else None
        elif section.type != "content":
            last_heading = None
        blocks = section_blocks(section)
        for j, block in enumerate(blocks):
            path = f"sections.{index}.content.{j}"
            if block.type == "heading":
                _heading(block.text, path, rule.headings, emit, block.markup)
                if rule.headings and rule.headings.hierarchy and block.level > level + 1:
                    emit("heading_level", path, f"Heading level jumps from {level} to {block.level}", "error")
                if forbid_consecutive and last_heading is not None:
                    emit(
                        "consecutive_headings",
                        path,
                        f"Consecutive headings without intervening content: {last_heading[1]!r} and {block.text!r}",
                        "error",
                    )
                push_heading(block.level, path, block.text)
                level = block.level
                last_heading = (path, block.text)
            else:
                if _block_has_content(block):
                    last_heading = None
                if block.type in ("bullet_list", "numbered_list"):
                    _list_punctuation(blocks, j, path, rule.list_punctuation, emit)
                elif block.type == "callout" and block.content:
                    if rule.mentions_before:
                        if block.title:
                            mentioned.update(_find_ref_keys(block.title))
                    for c_idx, child in enumerate(block.content):
                        c_path = f"{path}.content.{c_idx}"
                        if child.type in ("bullet_list", "numbered_list"):
                            _list_punctuation(block.content, c_idx, c_path, rule.list_punctuation, emit)
                        if child.type == "code":
                            cname = child.id
                            if cname and rule.mentions_before and cname in mentioned_anywhere and cname not in mentioned:
                                emit("late_mention", c_path, f"Introduce {cname} before its placement", "error")
                        if rule.mentions_before:
                            for text in _block_ref_texts(child, config.footnotes, tables):
                                mentioned.update(_find_ref_keys(text))
            if block.type in ("figure", "table", "code"):
                name = block.id or getattr(block, "ref", None)
                if name and rule.mentions_before and name in mentioned_anywhere and name not in mentioned:
                    emit("late_mention", path, f"Introduce {name} before its placement", "error")
                if rule.require_figure_captions and block.type == "figure":
                    caption = block.caption if block.caption is not None else captions[block.ref]
                    if not (caption or "").strip():
                        emit("figure_caption", path, f"Figure {name} needs a caption", "error")
            elif block.type == "figure_group":
                if rule.mentions_before:
                    targets = ([block.id] if block.id else []) + [
                        sub.id or sub.ref for sub in block.subfigures
                    ]
                    for name in targets:
                        if name in mentioned_anywhere and name not in mentioned:
                            emit("late_mention", path, f"Introduce {name} before its placement", "error")
                if rule.require_figure_captions and not (block.caption or "").strip():
                    label = block.id or f"#{j + 1}"
                    emit("figure_caption", path, f"Figure group {label} needs a caption", "error")
            if rule.mentions_before and not (block.type == "callout" and block.content):
                for text in _block_ref_texts(block, config.footnotes, tables):
                    mentioned.update(_find_ref_keys(text))
    if min_sub is not None:
        while heading_stack:
            _, h_path, h_title, count = heading_stack.pop()
            if 0 < count < min_sub:
                emit(
                    "min_subsections",
                    h_path,
                    f"Heading {h_title!r} has only {count} subsection(s), minimum is {min_sub}",
                    "error",
                )
    _check_abbreviations(config, rule, emit)
    _check_forbid_unused(
        config,
        rule,
        emit,
        inherited_tables=inherited_tables,
        inherited_figures=inherited_figures,
        inherited_references=inherited_references,
    )
