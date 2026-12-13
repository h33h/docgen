"""Navigation of the source-level outline shared by Textual and Tk."""

from __future__ import annotations

import json

from .editing import json_text
from .presets import presets
from .workspace import Workspace


def label(item: dict) -> str:
    name = next(
        (
            item[key]
            for key in ("title", "text", "caption", "ref", "source", "id", "role")
            if isinstance(item.get(key), str) and item[key].strip()
        ),
        "",
    )
    return "  ·  ".join(filter(None, (item.get("type"), " ".join(name.split())[:85])))


class Structure:
    """Present source indexes even when a slide expands to several generated slides."""

    def __init__(self, state: Workspace, target=None):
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
        self.key = self.primary
        self.reload()

    def reload(self, index=0):
        top = self.state.collection(self.primary, self.target)
        if self.kind == "document":
            self.menu = {"sections": "Разделы"}
            for i, section in enumerate(top.items):
                if section["type"] == "content":
                    name = section.get("title") or section.get("role") or section.get("content_file") or ""
                    self.menu[f"blocks.{i}"] = f"Блоки · {i + 1}  {name}"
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
        child = "blocks" if self.primary == "sections" else "components"
        key = f"{child}.{self.index}"
        return key if self.key == self.primary and key in self.menu else None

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
