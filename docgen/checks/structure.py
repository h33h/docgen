"""Semantic checks on author-assigned roles, independent of document subject."""

from docgen.config.citations import iter_citation_text
from docgen.config.document import section_blocks
from docgen.config.numbering import REF_PATTERN


def _heading(text, path, rules, emit):
    if not rules:
        return
    title = text.strip()
    if rules.initial_capital and next((c for c in title if c.isalpha()), "").islower():
        emit("heading_case", path, "Start headings with a capital letter", "error")
    if rules.no_final_period and title.endswith("."):
        emit("heading_period", path, "Remove the final period from the heading", "error")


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
            if block.type in ("paragraph", "heading"):
                text = block.text
            elif block.type in ("numbered_list", "bullet_list"):
                text = " ".join(block.items)
            if not text.strip() or text.upper() != text:
                emit("block_case", f"{path}.content.{j}", f"Use uppercase for {name}", "error")


def structure_checks(config, rule, emit):
    seen = set()
    captions = {item.id: item.caption for item in config.resources.figures}
    mentioned = set()
    mentioned_anywhere = set()
    if rule.mentions_before:
        mentioned_anywhere = {key for text in iter_citation_text(config) for key in REF_PATTERN.findall(text)}
    for index, section in enumerate(config.sections):
        role = section.role or section.type
        if requirement := rule.section_rules.get(role):
            _section(section, role, requirement, index, seen, emit)
        seen.add(role)
        level = getattr(section, "level", 1) if section.title else 0
        if section.title:
            _heading(section.title, f"sections.{index}.title", rule.headings, emit)
            mentioned.update(REF_PATTERN.findall(section.title))
        for j, block in enumerate(section_blocks(section)):
            path = f"sections.{index}.content.{j}"
            if block.type == "heading":
                _heading(block.text, path, rule.headings, emit)
                if rule.headings and rule.headings.hierarchy and block.level > level + 1:
                    emit("heading_level", path, f"Heading level jumps from {level} to {block.level}", "error")
                level = block.level
            if block.type in ("figure", "table"):
                name = block.id or block.ref
                if rule.mentions_before and name in mentioned_anywhere and name not in mentioned:
                    emit("late_mention", path, f"Introduce {name} before its placement", "error")
                if rule.require_figure_captions and block.type == "figure":
                    caption = block.caption if block.caption is not None else captions[block.ref]
                    if not (caption or "").strip():
                        emit("figure_caption", path, f"Figure {name} needs a caption", "error")
            if rule.mentions_before and block.type in (
                "paragraph",
                "heading",
                "bullet_list",
                "numbered_list",
            ):
                for text in [block.text] if hasattr(block, "text") else block.items:
                    mentioned.update(REF_PATTERN.findall(text))
