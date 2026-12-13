"""Navigation of the source-level outline shared by Textual and Tk."""

from __future__ import annotations

import json
from pathlib import Path
import re

from .editing import json_text
from .presets import presets
from .workspace import Workspace

_SECTION_BLOCK_RE = re.compile(r"^sections\.(\d+)\.content\.(\d+)(?:\.|$)")
_SECTION_RE = re.compile(r"^sections\.(\d+)(?:\.|$)")
_SLIDE_COMP_RE = re.compile(r"^slides\.(\d+)\.components\.(\d+)(?:\.|$)")
_SLIDE_RE = re.compile(r"^slides\.(\d+)(?:\.|$)")
_REF_RE = re.compile(r"^references\.(\d+)(?:\.|$)")
_TABLE_RE = re.compile(r"^resources\.tables\.(\d+)(?:\.|$)")
_FIG_RE = re.compile(r"^resources\.figures\.(\d+)(?:\.|$)")


def label(item: dict) -> str:
    name = next(
        (
            item[key]
            for key in (
                "title",
                "term",
                "text",
                "caption",
                "expression",
                "code",
                "ref",
                "source",
                "id",
                "role",
                "variant",
            )
            if isinstance(item.get(key), str) and item[key].strip()
        ),
        "",
    )
    return "  ·  ".join(filter(None, (item.get("type"), " ".join(name.split())[:85])))


def resolve_issue_location(state: Workspace, issue) -> tuple[str, str, str, int | None] | None:
    """Map a check Issue to an editor destination: ('structure'|'field', target, key, index)."""
    if not state.projects:
        return None
    issue_source = Path(issue.source).resolve(strict=False)
    project = None
    for candidate in state.projects:
        if candidate.source.resolve(strict=False) == issue_source:
            project = candidate
            break
        if any(origin.resolve(strict=False) == issue_source for origin in candidate.origins.values()):
            project = candidate
            break
    if project is None:
        for candidate in state.projects:
            if any(dep.resolve(strict=False) == issue_source for dep in candidate.dependencies):
                project = candidate
                break
    if project is None:
        # Infer by path prefix if source wasn't matched directly
        if issue.path.startswith("slides."):
            project = next((p for p in state.projects if p.config.kind == "presentation"), state.projects[0])
        elif issue.path.startswith(("sections.", "references.")):
            project = next((p for p in state.projects if p.config.kind == "document"), state.projects[0])
        else:
            project = state.projects[0]

    target = project.target_name
    path = issue.path or ""

    if path.startswith("variables"):
        return ("field", target, "variables", None)
    if path.startswith("style_profile"):
        return ("field", target, "style_profile", None)

    if project.config.kind == "document":
        if match := _SECTION_BLOCK_RE.match(path):
            sec_idx, blk_idx = int(match[1]), int(match[2])
            raw_sec = project.section_index_map.get(sec_idx, sec_idx)
            raw_blk = project.block_index_map.get((sec_idx, blk_idx), blk_idx)
            try:
                col = state.collection("blocks", target, raw_sec)
                idx = 0 if col.markdown else min(raw_blk, max(0, len(col.items) - 1))
                return ("structure", target, f"blocks.{raw_sec}", idx)
            except ValueError:
                return ("structure", target, "sections", raw_sec)
        if match := _SECTION_RE.match(path):
            raw_sec = project.section_index_map.get(int(match[1]), int(match[1]))
            return ("structure", target, "sections", raw_sec)
        if path == "sections":
            return ("structure", target, "sections", 0)
        if match := _REF_RE.match(path):
            return ("structure", target, "references", int(match[1]))
    else:
        if match := _SLIDE_COMP_RE.match(path):
            slide_idx, comp_idx = int(match[1]), int(match[2])
            raw_slide = project.slide_index_map.get(slide_idx, slide_idx)
            try:
                col = state.collection("components", target, raw_slide)
                return ("structure", target, f"components.{raw_slide}", min(comp_idx, max(0, len(col.items) - 1)))
            except ValueError:
                return ("structure", target, "slides", raw_slide)
        if match := _SLIDE_RE.match(path):
            raw_slide = project.slide_index_map.get(int(match[1]), int(match[1]))
            return ("structure", target, "slides", raw_slide)

    if match := _TABLE_RE.match(path):
        return ("structure", target, "tables", int(match[1]))
    if match := _FIG_RE.match(path):
        return ("structure", target, "charts", int(match[1]))
    primary = "sections" if project.config.kind == "document" else "slides"
    return ("structure", target, primary, 0)


class Structure:
    """Present source indexes even when a slide expands to several generated slides."""

    def __init__(self, state: Workspace, target=None, *, initial_key: str | None = None, initial_index: int = 0):
        self.state = state
        selected = (
            state.projects[0]
            if target in ("all", None)
            else next(
                (p for p in state.projects if p.target_name == target or p.config.kind == target),
                state.projects[0],
            )
        )
        self.target = selected.target_name
        self.kind = selected.config.kind
        self.primary = "sections" if self.kind == "document" else "slides"
        self.key = initial_key or self.primary
        self.reload(initial_index)

    def reload(self, index=0):
        top = self.state.collection(self.primary, self.target)
        if self.kind == "document":
            self.menu = {"sections": "Разделы"}
            for i, section in enumerate(top.items):
                if section["type"] == "content":
                    name = section.get("title") or section.get("role") or section.get("content_file") or ""
                    self.menu[f"blocks.{i}"] = f"Блоки · {i + 1}  {name}"
                elif section["type"] == "glossary":
                    name = section.get("title") or "Глоссарий"
                    self.menu[f"glossary.{i}"] = f"Глоссарий · {i + 1}  {name}"
            self.menu["references"] = "Источники"
        else:
            self.menu = {"slides": "Слайды"}
            for i, slide in enumerate(top.items):
                if slide["type"] == "composition":
                    self.menu[f"components.{i}"] = f"Компоненты · {i + 1}  {slide.get('title') or ''}"
        self.menu.update(charts="Графики и изображения", tables="Таблицы")
        if self.key == self.primary or self.key not in self.menu:
            self.key = self.primary
            self.collection = top
            self.select(index)
        else:
            self.open(self.key, index)

    def open(self, key: str, index=0):
        subject, _, parent = key.partition(".")
        collection = self.state.collection(subject, self.target, int(parent) if parent else None)
        self.key = key
        self.collection = collection
        self.select(index)

    @property
    def child(self) -> str | None:
        if self.key != self.primary or self.index is None:
            return None
        if self.primary == "sections":
            for prefix in ("blocks", "glossary"):
                key = f"{prefix}.{self.index}"
                if key in self.menu:
                    return key
            return None
        key = f"components.{self.index}"
        return key if key in self.menu else None

    def select(self, index):
        self.items = self.collection.items
        self.index = min(index, len(self.items) - 1) if self.items else None
        self.item = self.items[self.index] if self.index is not None else None
        self.adding = False

    @property
    def presets(self):
        return presets(self.collection, self.items)

    def create(self, preset=None):
        if self.collection.markdown:
            raise ValueError("Редактируйте главу Markdown целиком.")
        choices = self.presets
        item = choices.get(preset or next(iter(choices)))
        if item is None:
            raise ValueError("Выберите тип элемента.")
        if self.collection.subject == "components":
            from docgen.config.presentation import CompositionSlide

            slides = self.state.collection("slides", self.target)
            layout = slides.items[self.collection.parent].get(
                "layout", CompositionSlide.model_fields["layout"].default
            )
            slots = slides.project.config.style_profile.layout.slots(layout)
            occupied = {c["slot"] for c in self.items}
            slot = next((key for key in slots if key not in occupied), None)
            if slot is None:
                raise ValueError("Свободных областей нет. Измените макет или состав слайда.")
            item["slot"] = slot
        self.item = item
        self.adding = True

    @property
    def text(self):
        if self.item is None:
            return ""
        if self.collection.markdown:
            return self.item["text"]
        return json_text(self.item)

    def write(self, text: str):
        item = {"type": "markdown", "text": text} if self.collection.markdown else json.loads(text)
        if self.adding:
            position = self.collection.apply("add", item=item)
        else:
            position = self.collection.apply("replace", self.index, item)
        self.reload(position)

    def move(self, destination: int):
        position = self.collection.apply("move", self.index, destination=destination)
        self.reload(position)

    def remove(self):
        position = self.collection.apply("remove", self.index)
        self.reload(position)
