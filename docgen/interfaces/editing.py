"""Address raw project collections without materializing computed or inherited values."""

from __future__ import annotations

import json
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from threading import RLock
from typing import Literal

from docgen.application import load_targets
from docgen.config.loader import LoadedProject
from docgen.config.paths import resolve_project_path
from docgen.io import atomic_save
from docgen.project.files import inherit, proposed_json, read_json

Subject = Literal["sections", "blocks", "slides", "components", "charts", "tables", "references"]
Operation = Literal["add", "update", "replace", "move", "remove"]
_NAMES = {
    "sections": "sections",
    "blocks": "sections",
    "slides": "slides",
    "components": "slides",
    "charts": "resources",
    "tables": "resources",
    "references": "references",
}
_LOCK = RLock()
_STALE = "Файл изменился на диске. Откройте редактор заново."


def json_text(data) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def save_candidate(source: Path, tool: str | None, path: Path, original: bytes, candidate: str):
    """Check all open targets with the proposed bytes before touching the destination."""

    def unchanged():
        if (
            source.resolve(strict=True) != source
            or path.resolve(strict=True) != path
            or path.read_bytes() != original
        ):
            raise ValueError(_STALE)

    with _LOCK:
        unchanged()
        with proposed_json(path, candidate):
            projects = load_targets(source, tool)
            if not any(
                path == p.source or any(d.resolve() == path for d in p.dependencies) for p in projects
            ):
                raise ValueError("Этот файл больше не используется в проекте.")
        unchanged()
        atomic_save(lambda name: Path(name).write_text(candidate, encoding="utf-8"), path)


def _position(index, length, *, insert=False):
    if type(index) is not int or index < 0 or index >= length + int(insert):
        raise ValueError(f"Недоступная позиция {index}")
    return index


def _owner(project: LoadedProject, field: str, child: str | None):
    """An inherited list belongs to its nearest defining file. Never flatten its template."""
    origins = {}
    raw = inherit(project.root, read_json(project.source), "template", (project.source,), origins=origins)
    value = raw.get(field)
    if isinstance(value, str):
        return resolve_project_path(project.root, Path(value)), ()
    if (
        field == "resources"
        and project.config.kind == "presentation"
        and project.config.source_document
        and field not in raw
    ):
        raise ValueError("Общие графики и таблицы редактируются в исходном документе.")
    key = f"{field}.{child}" if child else field
    owner = origins.get(key) if not child or child in (value or {}) else None
    path = resolve_project_path(project.root, Path(owner)) if owner else project.source
    return path, (field,)


def _locate(project: LoadedProject, subject: Subject, parent: int | None):
    field = _NAMES[subject]
    child = {"charts": "figures", "tables": "tables"}.get(subject)
    path, keys = _owner(project, field, child)
    if child:
        return path, (*keys, child)
    if subject == "components":
        return path, (*keys, parent, "components")
    if subject == "blocks":
        if parent in project.origins:
            return project.origins[parent], ()
        return path, (*keys, parent, "content")
    return path, keys


def _items(data, keys):
    for key in keys:
        if isinstance(key, int):
            data = data[_position(key, len(data))]
        elif isinstance(data, dict):
            data = data.setdefault(key, {} if key == "resources" else [])
        else:
            raise ValueError("Невозможно открыть список элементов")
    if not isinstance(data, list):
        raise ValueError("Ожидается список элементов")
    return data


@dataclass(frozen=True)
class Collection:
    """Snapshot of one editable JSON list, or the complete text of one Markdown chapter."""

    source: Path
    tool: str | None
    project: LoadedProject
    subject: Subject
    parent: int | None
    path: Path
    keys: tuple[str | int, ...]
    original: bytes

    @classmethod
    def open(cls, source: Path, subject: Subject, target=None, parent=None, *, tool=None):
        if subject not in _NAMES:
            raise ValueError(f"Недоступное содержимое  {subject}")
        required = {
            "sections": "document",
            "blocks": "document",
            "references": "document",
            "slides": "presentation",
            "components": "presentation",
        }.get(subject)
        only = target if target and target != "all" else (required or tool)
        if (required and required != only) or (tool and tool != only):
            raise ValueError("Выбранный формат не поддерживает эту операцию.")
        project = load_targets(source, only)[0]
        if subject in ("blocks", "components"):
            if type(parent) is not int or parent < 0:
                raise ValueError("Выберите раздел или слайд.")
            if subject == "blocks":
                sections = project.config.sections
                if sections[_position(parent, len(sections))].type != "content":
                    raise ValueError("Для блоков нужен раздел content.")
            else:
                slides = cls.open(source, "slides", only, tool=tool).items
                if slides[_position(parent, len(slides))]["type"] != "composition":
                    raise ValueError("Для компонентов нужен слайд composition.")
        elif parent is not None:
            raise ValueError("Эта коллекция не требует родительского элемента.")
        path, keys = _locate(project, subject, parent)
        if path.name.lower().endswith(".csl.json") or path.suffix.lower() not in (
            {".json", ".markdown", ".md"} if subject == "blocks" else {".json"}
        ):
            raise ValueError("Редактировать можно только JSON и главы Markdown.")
        return cls(source, tool, project, subject, parent, path, keys, path.read_bytes())

    @property
    def markdown(self):
        return self.path.suffix.lower() in {".md", ".markdown"}

    @property
    def items(self) -> list[dict]:
        if self.markdown:
            return [{"type": "markdown", "text": self.original.decode("utf-8")}]
        return _items(json.loads(self.original), self.keys)

    @property
    def revision(self):
        location = json.dumps([str(self.path), self.keys]).encode()
        return sha256(location + self.original).hexdigest()

    def _draft(self, operation, index, item, destination=None):
        if operation != "move" and destination is not None:
            raise ValueError("Позиция назначения нужна только для перемещения.")
        if operation in ("add", "update", "replace"):
            if not isinstance(item, dict):
                raise ValueError("Нужен JSON-объект")
        elif item is not None:
            raise ValueError("Эта операция не принимает элемент.")
        if self.markdown:
            if (
                operation not in {"update", "replace"}
                or set(item) - {"type", "text"}
                or (item.get("type", "markdown") != "markdown" or not isinstance(item.get("text"), str))
            ):
                raise ValueError("Редактируйте главу Markdown целиком.")
            _position(index, 1)
            candidate = item["text"]
        else:
            raw = json.loads(self.original)
            items = _items(raw, self.keys)
            if operation == "add":
                index = len(items) if index is None else _position(index, len(items), insert=True)
                items.insert(index, item)
            else:
                _position(index, len(items))
                if operation == "update":
                    items[index] = items[index] | item
                elif operation == "replace":
                    items[index] = item
                elif operation == "move":
                    _position(destination, len(items))
                    items.insert(destination, items.pop(index))
                    index = destination
                elif operation == "remove":
                    items.pop(index)
                else:
                    raise ValueError(f"Неизвестная операция  {operation}")
            candidate = json_text(raw)
        return candidate, index

    def preview(self, index: int | None, item: dict):
        """Resolve the unsaved item through the normal loader. No output files are written."""
        candidate, position = self._draft("add" if index is None else "replace", index, item)
        if self.subject in ("slides", "components"):
            # A linked outline may expand to any number of slides. Isolate the source
            # slide so the selected raw index never targets an unrelated slide.
            raw = json.loads(candidate)
            keys = self.keys[:-2] if self.subject == "components" else self.keys
            slides = _items(raw, keys)
            slides[:] = [slides[self.parent if self.subject == "components" else position]]
            candidate, position = json_text(raw), 0
        with proposed_json(self.path, candidate):
            preview = load_targets(self.source, self.project.config.kind)[0]
        return preview, position

    def move_slot(self, source: str, target: str):
        """Exchange slots in one validated proposal, even when both are occupied."""
        if self.subject != "components" or source not in {i["slot"] for i in self.items}:
            raise ValueError("Выберите компонент слайда.")
        raw = json.loads(self.original)
        for component in _items(raw, self.keys):
            if component["slot"] == source:
                component["slot"] = target
            elif component["slot"] == target:
                component["slot"] = source
        self._commit(json_text(raw))

    def apply(
        self,
        operation: Operation,
        index: int | None = None,
        item: dict | None = None,
        *,
        destination: int | None = None,
        revision: str | None = None,
    ) -> int:
        """Write one operation, using zero-based positions in the source list."""
        if revision is not None and revision != self.revision:
            raise ValueError(_STALE)
        candidate, position = self._draft(operation, index, item, destination)
        self._commit(candidate)
        return position

    def _commit(self, candidate):
        with _LOCK:
            current = self.open(
                self.source, self.subject, self.project.config.kind, self.parent, tool=self.tool
            )
            if current.revision != self.revision:
                raise ValueError(_STALE)
            save_candidate(self.source, self.tool, self.path, self.original, candidate)
