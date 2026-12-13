"""Address raw project collections without materializing computed or inherited values."""

from __future__ import annotations

import json
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from threading import RLock
from typing import Any, Literal

from docgen.application import load_targets
from docgen.config.loader import LoadedProject
from docgen.config.paths import resolve_project_path
from docgen.io import staged_outputs
from docgen.project.files import inherit, merge, proposed_files, proposed_json, read_json

Subject = Literal["sections", "blocks", "glossary", "slides", "components", "charts", "tables", "references"]
Operation = Literal["add", "update", "replace", "move", "remove"]
ConfigFieldName = Literal[
    "variables", "datasets", "metrics", "units", "footnotes", "style_profile", "rules", "profiles"
]
FieldOperation = Literal["set", "merge", "delete"]
_CONFIG_FIELDS = frozenset(
    {"variables", "datasets", "metrics", "units", "footnotes", "style_profile", "rules", "profiles"}
)
_NAMES = {
    "sections": "sections",
    "blocks": "sections",
    "glossary": "sections",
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


def save_candidates(
    source: Path,
    tool: str | None,
    originals: dict[Path, bytes],
    candidates: dict[Path, str],
    *,
    watch_unchanged: dict[Path, bytes] | None = None,
):
    """Validate all targets with proposed multi-file edits and commit atomically via staged_outputs."""
    if not candidates or set(originals) != set(candidates):
        raise ValueError("Нет изменений для сохранения.")

    checked = {**originals, **(watch_unchanged or {})}

    def unchanged():
        if source.resolve(strict=True) != source:
            raise ValueError(_STALE)
        for path, original in checked.items():
            if path.resolve(strict=True) != path or path.read_bytes() != original:
                raise ValueError(_STALE)

    with _LOCK:
        unchanged()
        with proposed_files(candidates):
            projects = load_targets(source, tool=tool)
            for path in candidates:
                if not any(
                    path == p.source or any(d.resolve() == path for d in p.dependencies) for p in projects
                ):
                    raise ValueError("Этот файл больше не используется в проекте.")
        unchanged()
        targets = list(candidates)
        with staged_outputs(targets) as staged:
            for path, dest in zip(targets, staged):
                dest.write_text(candidates[path], encoding="utf-8")


def save_candidate(source: Path, tool: str | None, path: Path, original: bytes, candidate: str):
    """Check all open targets with the proposed bytes before touching the destination."""
    save_candidates(source, tool, {path: original}, {path: candidate})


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
    if subject == "glossary":
        raw_sections = _items(read_json(path), keys)
        entry = raw_sections[_position(parent, len(raw_sections))]
        if isinstance(entry, dict) and isinstance(entry.get("entries"), str):
            return resolve_project_path(project.root, Path(entry["entries"])), ()
        return path, (*keys, parent, "entries")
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
            "glossary": "document",
            "references": "document",
            "slides": "presentation",
            "components": "presentation",
        }.get(subject)
        only = target if target and target != "all" else (required or tool)
        project = load_targets(source, only, tool=tool)[0]
        if (required and project.config.kind != required) or (tool and project.config.kind != tool):
            raise ValueError("Выбранный формат не поддерживает эту операцию.")
        if subject in ("blocks", "glossary", "components"):
            if type(parent) is not int or parent < 0:
                raise ValueError("Выберите раздел или слайд.")
            if subject == "blocks":
                sections = project.config.sections
                if sections[_position(parent, len(sections))].type != "content":
                    raise ValueError("Для блоков нужен раздел content.")
            elif subject == "glossary":
                sections = project.config.sections
                if sections[_position(parent, len(sections))].type != "glossary":
                    raise ValueError("Для терминов нужен раздел glossary.")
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
            preview = load_targets(self.source, self.project.target_name, tool=self.tool)[0]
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
                self.source, self.subject, self.project.target_name, self.parent, tool=self.tool
            )
            if current.revision != self.revision:
                raise ValueError(_STALE)
            save_candidate(self.source, self.tool, self.path, self.original, candidate)


def _revision_token(path: Path, keys: tuple[str | int, ...], original: bytes) -> str:
    location = json.dumps([str(path), list(keys)]).encode()
    return sha256(location + original).hexdigest()


def _parse_key_path(field: ConfigFieldName, key_path: str | None) -> tuple[str, ...]:
    if key_path is None:
        return ()
    if not isinstance(key_path, str) or not key_path.strip():
        raise ValueError("key_path must be a non-empty string")
    if field == "units":
        # Unit keys are dataset.column strings (e.g. "times.before").
        return (key_path,)
    parts = key_path.split(".")
    if any(not part for part in parts):
        raise ValueError(f"invalid key_path: {key_path!r}")
    return tuple(parts)


def _locate_config_field(
    project: LoadedProject, field: ConfigFieldName, key_path: str | None
) -> tuple[Path, tuple[str | int, ...], tuple[str, ...]]:
    if field not in _CONFIG_FIELDS:
        raise ValueError(f"Недоступное поле конфигурации: {field}")
    if field == "footnotes" and project.config.kind != "document":
        raise ValueError("Поле footnotes поддерживается только для документов.")
    segments = _parse_key_path(field, key_path)
    origins: dict[str, str] = {}
    local_raw = read_json(project.source)
    raw = inherit(project.root, local_raw, "template", (project.source,), origins=origins)

    if field == "rules":
        owner = origins.get("rules")
        cfg_path = resolve_project_path(project.root, Path(owner)) if owner else project.source
        if segments and segments[0].isdigit():
            rule_idx = int(segments[0])
            rules_list = raw.get("rules", [])
            if not isinstance(rules_list, list) or rule_idx < 0 or rule_idx >= len(rules_list):
                raise ValueError(f"Недоступный индекс правила: {rule_idx}")
            entry = rules_list[rule_idx]
            if isinstance(entry, str):
                ext_path = resolve_project_path(project.root, Path(entry))
                return ext_path, (), segments[1:]
            return cfg_path, ("rules", rule_idx), segments[1:]
        return cfg_path, ("rules",), segments

    value = raw.get(field)
    if isinstance(value, str):
        ext_path = resolve_project_path(project.root, Path(value))
        return ext_path, (), segments
    if field in local_raw:
        owner_path = project.source
    else:
        owner_rel = origins.get(field)
        if owner_rel is None:
            prefix = f"{field}."
            matching = {orig for k, orig in origins.items() if k.startswith(prefix)}
            owner_rel = next(iter(matching)) if len(matching) == 1 else None
        owner_path = resolve_project_path(project.root, Path(owner_rel)) if owner_rel else project.source
    return owner_path, (field,), segments


def _field_default(field: ConfigFieldName, kind: str) -> Any:
    if field == "rules":
        return []
    if field == "style_profile":
        return {"kind": f"{kind}_style"}
    return {}


def _get_nested(root_val: Any, sub_keys: tuple[str, ...]) -> Any:
    cur = root_val
    idx = 0
    while idx < len(sub_keys):
        seg = sub_keys[idx]
        if isinstance(cur, dict):
            joined = ".".join(sub_keys[idx:])
            if joined in cur:
                return cur[joined]
            if seg not in cur:
                raise ValueError(f"Ключ не найден: {'.'.join(sub_keys)}")
            cur = cur[seg]
        elif isinstance(cur, list) and seg.isdigit():
            pos = _position(int(seg), len(cur))
            cur = cur[pos]
        else:
            raise ValueError(f"Невозможно прочитать путь: {'.'.join(sub_keys)}")
        idx += 1
    return cur


def _apply_field_edit(
    raw: Any,
    keys: tuple[str | int, ...],
    sub_keys: tuple[str, ...],
    field: ConfigFieldName,
    kind: str,
    operation: FieldOperation,
    value: Any,
) -> Any:
    if operation not in {"set", "merge", "delete"}:
        raise ValueError(f"Неизвестная операция: {operation}")
    if operation == "merge" and not isinstance(value, dict):
        raise ValueError("Операция merge требует JSON-объект.")
    if operation == "delete" and value is not None:
        raise ValueError("Операция delete не принимает value.")

    # Resolve container up to `keys`
    if not keys:
        if not sub_keys:
            if operation == "set":
                return value
            if operation == "merge":
                if not isinstance(raw, dict):
                    raise ValueError("Ожидается JSON-объект для merge.")
                return merge(raw, value)
            return {} if field != "rules" else []
        target_container = raw
    else:
        if not isinstance(raw, dict):
            raise ValueError("Ожидается корневой JSON-объект.")
        if len(keys) == 1 and not sub_keys:
            top = keys[0]
            if operation == "set":
                raw[top] = value
                return raw
            if operation == "merge":
                existing = raw.get(top)
                if existing is None:
                    existing = _field_default(field, kind)
                if not isinstance(existing, dict):
                    raise ValueError(f"Поле {field} не является JSON-объектом.")
                raw[top] = merge(existing, value)
                return raw
            raw.pop(top, None)
            return raw

        # Navigate into keys (creating missing top-level inline dict/list if needed)
        cur = raw
        for k in keys:
            if isinstance(k, int):
                if not isinstance(cur, list):
                    raise ValueError("Ожидается список.")
                cur = cur[_position(k, len(cur))]
            else:
                if k not in cur:
                    if operation == "delete":
                        raise ValueError(f"Поле {field} отсутствует.")
                    cur[k] = _field_default(field, kind)
                cur = cur[k]
        if not sub_keys:
            # e.g., keys == ("rules", idx)
            parent_list = raw[keys[0]]
            idx = keys[1]
            if operation == "set":
                parent_list[idx] = value
            elif operation == "merge":
                if not isinstance(parent_list[idx], dict):
                    raise ValueError("Ожидается JSON-объект для merge.")
                parent_list[idx] = merge(parent_list[idx], value)
            else:
                parent_list.pop(idx)
            return raw
        target_container = cur

    # Navigate sub_keys inside target_container (supporting flat dotted keys like "a.b")
    cur = target_container
    idx = 0
    last: str | None = None
    while idx < len(sub_keys):
        if isinstance(cur, dict):
            joined = ".".join(sub_keys[idx:])
            if joined in cur:
                last = joined
                break
        if idx == len(sub_keys) - 1:
            last = sub_keys[idx]
            break
        seg = sub_keys[idx]
        if isinstance(cur, dict):
            if seg not in cur:
                if operation == "delete":
                    raise ValueError(f"Ключ не найден: {'.'.join(sub_keys)}")
                cur[seg] = {}
            cur = cur[seg]
        elif isinstance(cur, list) and seg.isdigit():
            cur = cur[_position(int(seg), len(cur))]
        else:
            raise ValueError(f"Невозможно перейти по пути: {'.'.join(sub_keys)}")
        idx += 1

    assert last is not None
    if isinstance(cur, dict):
        if operation == "set":
            cur[last] = value
        elif operation == "merge":
            existing = cur.get(last, {})
            if not isinstance(existing, dict):
                raise ValueError(f"Значение по пути {'.'.join(sub_keys)} не является JSON-объектом.")
            cur[last] = merge(existing, value)
        else:
            if last not in cur:
                raise ValueError(f"Ключ не найден: {'.'.join(sub_keys)}")
            del cur[last]
    elif isinstance(cur, list) and last.isdigit():
        pos = _position(int(last), len(cur))
        if operation == "set":
            cur[pos] = value
        elif operation == "merge":
            if not isinstance(cur[pos], dict):
                raise ValueError("Ожидается JSON-объект для merge.")
            cur[pos] = merge(cur[pos], value)
        else:
            cur.pop(pos)
    else:
        raise ValueError(f"Невозможно изменить путь: {'.'.join(sub_keys)}")
    return raw


@dataclass(frozen=True)
class ConfigField:
    """Snapshot of one editable config field (inline or external JSON) with revision tracking."""

    source: Path
    tool: str | None
    project: LoadedProject
    field: ConfigFieldName
    key_path: str | None
    path: Path
    keys: tuple[str | int, ...]
    sub_keys: tuple[str, ...]
    original: bytes

    @classmethod
    def open(
        cls,
        source: Path,
        field: ConfigFieldName,
        target: str | None = None,
        key_path: str | None = None,
        *,
        tool: str | None = None,
    ) -> ConfigField:
        only = target if target and target != "all" else ("document" if field == "footnotes" else tool)
        project = load_targets(source, only, tool=tool)[0]
        path, keys, sub_keys = _locate_config_field(project, field, key_path)
        if path.suffix.lower() != ".json":
            raise ValueError("Редактировать можно только JSON-файлы.")
        return cls(source, tool, project, field, key_path, path, keys, sub_keys, path.read_bytes())

    @property
    def revision(self) -> str:
        return _revision_token(self.path, self.keys, self.original)

    @property
    def value(self) -> Any:
        raw = json.loads(self.original)
        cur = raw
        for k in self.keys:
            if isinstance(k, int):
                cur = cur[_position(k, len(cur))]
            elif isinstance(cur, dict):
                if k not in cur:
                    cur = _field_default(self.field, self.project.config.kind)
                    break
                cur = cur[k]
            else:
                raise ValueError(f"Невозможно прочитать поле {self.field}")
        if self.sub_keys:
            return _get_nested(cur, self.sub_keys)
        return cur

    def apply(
        self,
        operation: FieldOperation,
        value: Any = None,
        *,
        revision: str | None = None,
    ) -> Any:
        if revision is not None and revision != self.revision:
            raise ValueError(_STALE)
        # Deleting an external rule reference removes the entry from the project's rules list
        # instead of overwriting the external rule file with [].
        if (
            operation == "delete"
            and self.field == "rules"
            and not self.keys
            and not self.sub_keys
            and self.key_path
            and self.key_path.strip().isdigit()
        ):
            if value is not None:
                raise ValueError("Операция delete не принимает value.")
            rule_idx = int(self.key_path.strip())
            origins: dict[str, str] = {}
            local_raw = read_json(self.project.source)
            inherit(self.project.root, local_raw, "template", (self.project.source,), origins=origins)
            owner = origins.get("rules")
            cfg_path = resolve_project_path(self.project.root, Path(owner)) if owner else self.project.source
            cfg_orig = cfg_path.read_bytes()
            cfg_raw = json.loads(cfg_orig)
            updated = _apply_field_edit(
                cfg_raw, ("rules", rule_idx), (), "rules", self.project.config.kind, "delete", None
            )
            candidate = json_text(updated)
            with _LOCK:
                current = self.open(
                    self.source, self.field, self.project.target_name, self.key_path, tool=self.tool
                )
                if current.revision != self.revision:
                    raise ValueError(_STALE)
                save_candidate(self.source, self.tool, cfg_path, cfg_orig, candidate)
            return updated
        raw = json.loads(self.original)
        updated = _apply_field_edit(
            raw, self.keys, self.sub_keys, self.field, self.project.config.kind, operation, value
        )
        candidate = json_text(updated)
        with _LOCK:
            current = self.open(
                self.source, self.field, self.project.target_name, self.key_path, tool=self.tool
            )
            if current.revision != self.revision:
                raise ValueError(_STALE)
            save_candidate(self.source, self.tool, self.path, self.original, candidate)
        return updated


def _pick_target(projects: list[LoadedProject], target: str | None, required: str | None) -> LoadedProject:
    if target and target != "all":
        for p in projects:
            if p.target_name == target:
                if required and p.config.kind != required:
                    raise ValueError("Выбранный формат не поддерживает эту операцию.")
                return p
        for p in projects:
            if p.config.kind == target:
                if required and p.config.kind != required:
                    raise ValueError("Выбранный формат не поддерживает эту операцию.")
                return p
        raise ValueError(f"Цель не найдена: {target}")
    if required:
        for p in projects:
            if p.config.kind == required:
                return p
        raise ValueError(f"Проект не содержит цель формата {required}")
    return projects[0]


def apply_batch(
    source: Path,
    operations: list[dict[str, Any]],
    revisions: dict[str, str] | None = None,
    *,
    tool: str | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    """Apply multiple collection and config-field edits transactionally with single validation."""
    if not isinstance(operations, list) or not operations:
        raise ValueError("operations must be a non-empty list")

    with _LOCK:
        projects = load_targets(source, tool=tool)
        originals: dict[Path, bytes] = {}
        working: dict[Path, str] = {}
        observed_revs: dict[Path, set[str]] = {}
        results: list[dict[str, Any]] = []

        def snap(path: Path) -> bytes:
            if path not in originals:
                raw_bytes = path.read_bytes()
                originals[path] = raw_bytes
                working[path] = raw_bytes.decode("utf-8")
                observed_revs.setdefault(path, set()).add(sha256(raw_bytes).hexdigest())
            return originals[path]

        for op_index, op in enumerate(operations):
            if not isinstance(op, dict):
                raise ValueError(f"operations[{op_index}]: expected object")
            has_collection = "collection" in op
            has_field = "field" in op
            if has_collection == has_field:
                raise ValueError(f"operations[{op_index}]: specify exactly one of 'collection' or 'field'")

            if has_collection:
                subject = op["collection"]
                if subject not in _NAMES:
                    raise ValueError(f"operations[{op_index}]: unknown collection {subject!r}")
                required = {
                    "sections": "document",
                    "blocks": "document",
                    "glossary": "document",
                    "references": "document",
                    "slides": "presentation",
                    "components": "presentation",
                }.get(subject)
                project = _pick_target(projects, op.get("target"), required)
                parent = op.get("parent")
                if subject in ("blocks", "glossary", "components"):
                    if type(parent) is not int or parent < 0:
                        raise ValueError(f"operations[{op_index}]: {subject} requires non-negative integer parent")
                elif parent is not None:
                    raise ValueError(f"operations[{op_index}]: {subject} does not take parent")
                with proposed_files(working):
                    if subject == "blocks":
                        sec_path, sec_keys = _owner(project, "sections", None)
                        sec_list = _items(read_json(sec_path), sec_keys)
                        sec_obj = sec_list[_position(parent, len(sec_list))]
                        if not isinstance(sec_obj, dict) or sec_obj.get("type") != "content":
                            raise ValueError("Блоки есть только у разделов content.")
                        if isinstance(sec_obj.get("content_file"), str):
                            file_path = resolve_project_path(project.root, Path(sec_obj["content_file"]))
                            keys: tuple[str | int, ...] = ()
                        else:
                            file_path, keys = sec_path, (*sec_keys, parent, "content")
                    elif subject == "glossary":
                        sec_path, sec_keys = _owner(project, "sections", None)
                        sec_list = _items(read_json(sec_path), sec_keys)
                        sec_obj = sec_list[_position(parent, len(sec_list))]
                        if not isinstance(sec_obj, dict) or sec_obj.get("type") != "glossary":
                            raise ValueError("Термины есть только у разделов glossary.")
                        if isinstance(sec_obj.get("entries"), str):
                            file_path = resolve_project_path(project.root, Path(sec_obj["entries"]))
                            keys = ()
                        else:
                            file_path, keys = sec_path, (*sec_keys, parent, "entries")
                    elif subject == "components":
                        slide_path, slide_keys = _owner(project, "slides", None)
                        slide_list = _items(read_json(slide_path), slide_keys)
                        slide_obj = slide_list[_position(parent, len(slide_list))]
                        if not isinstance(slide_obj, dict) or slide_obj.get("type") != "composition":
                            raise ValueError("Компоненты есть только у слайдов composition.")
                        file_path, keys = slide_path, (*slide_keys, parent, "components")
                    else:
                        file_path, keys = _locate(project, subject, parent)
                if file_path.name.lower().endswith(".csl.json") or file_path.suffix.lower() not in (
                    {".json", ".markdown", ".md"} if subject == "blocks" else {".json"}
                ):
                    raise ValueError("Редактировать можно только JSON и главы Markdown.")
                orig_bytes = snap(file_path)
                init_rev = _revision_token(file_path, keys, orig_bytes)
                observed_revs[file_path].add(init_rev)
                if op.get("revision") is not None and op["revision"] != init_rev:
                    raise ValueError(_STALE)
                col = Collection(
                    source,
                    tool,
                    project,
                    subject,
                    parent,
                    file_path,
                    keys,
                    working[file_path].encode("utf-8"),
                )
                candidate, pos = col._draft(
                    op.get("operation"),
                    op.get("index"),
                    op.get("item"),
                    op.get("destination"),
                )
                working[file_path] = candidate
                results.append(
                    {
                        "source": str(file_path.relative_to(root)) if root else str(file_path),
                        "collection": subject,
                        "operation": op.get("operation"),
                        "index": pos,
                    }
                )
            else:
                field_name = op["field"]
                if field_name not in _CONFIG_FIELDS:
                    raise ValueError(f"operations[{op_index}]: unknown field {field_name!r}")
                required = "document" if field_name == "footnotes" else None
                project = _pick_target(projects, op.get("target"), required)
                key_path = op.get("key_path")
                operation = op.get("operation", "set")
                with proposed_files(working):
                    file_path, keys, sub_keys = _locate_config_field(project, field_name, key_path)
                    if (
                        operation == "delete"
                        and field_name == "rules"
                        and not keys
                        and not sub_keys
                        and key_path
                        and key_path.strip().isdigit()
                    ):
                        rule_idx = int(key_path.strip())
                        origins: dict[str, str] = {}
                        inherit(project.root, read_json(project.source), "template", (project.source,), origins=origins)
                        owner = origins.get("rules")
                        file_path = resolve_project_path(project.root, Path(owner)) if owner else project.source
                        keys = ("rules", rule_idx)
                        sub_keys = ()
                if file_path.suffix.lower() != ".json":
                    raise ValueError("Редактировать можно только JSON-файлы.")
                orig_bytes = snap(file_path)
                init_rev = _revision_token(file_path, keys, orig_bytes)
                observed_revs[file_path].add(init_rev)
                if op.get("revision") is not None and op["revision"] != init_rev:
                    raise ValueError(_STALE)
                raw = json.loads(working[file_path])
                updated = _apply_field_edit(
                    raw, keys, sub_keys, field_name, project.config.kind, operation, op.get("value")
                )
                working[file_path] = json_text(updated)
                results.append(
                    {
                        "source": str(file_path.relative_to(root)) if root else str(file_path),
                        "field": field_name,
                        "key_path": key_path,
                        "operation": operation,
                    }
                )

        watch_unchanged: dict[Path, bytes] = {}
        if revisions is not None:
            if not isinstance(revisions, dict):
                raise ValueError("revisions must be an object mapping file paths to revision hashes")
            base_dir = root or source.parent
            allowed_files = set(originals) | {p.source for p in projects}
            for p in projects:
                allowed_files.update(d.resolve(strict=False) for d in p.dependencies)
            for rev_key, expected in revisions.items():
                rel = Path(rev_key)
                if not str(rev_key).strip() or rel.is_absolute() or ".." in rel.parts:
                    raise ValueError("use a workspace-relative path without '..'")
                rev_path = resolve_project_path(base_dir, rel)
                if rev_path not in allowed_files or not rev_path.is_file():
                    raise ValueError(f"Файл не относится к проекту: {rev_key}")
                orig_bytes = originals.get(rev_path)
                if orig_bytes is None:
                    orig_bytes = rev_path.read_bytes()
                    watch_unchanged[rev_path] = orig_bytes
                valid = set(observed_revs.get(rev_path, set()))
                valid.add(sha256(orig_bytes).hexdigest())
                # Also accept valid top-level and inline child collection/field revisions for this file.
                valid.add(_revision_token(rev_path, (), orig_bytes))
                for key_tuple in (
                    ("sections",),
                    ("slides",),
                    ("references",),
                    ("resources", "figures"),
                    ("resources", "tables"),
                    ("variables",),
                    ("datasets",),
                    ("metrics",),
                    ("units",),
                    ("footnotes",),
                    ("style_profile",),
                    ("rules",),
                    ("profiles",),
                ):
                    valid.add(_revision_token(rev_path, key_tuple, orig_bytes))
                if rev_path.suffix.lower() == ".json":
                    try:
                        parsed_orig = json.loads(orig_bytes)
                    except ValueError:
                        parsed_orig = None
                    if isinstance(parsed_orig, dict):
                        if isinstance(parsed_orig.get("sections"), list):
                            for idx in range(len(parsed_orig["sections"])):
                                valid.add(_revision_token(rev_path, ("sections", idx, "content"), orig_bytes))
                                valid.add(_revision_token(rev_path, ("sections", idx, "entries"), orig_bytes))
                        if isinstance(parsed_orig.get("slides"), list):
                            for idx in range(len(parsed_orig["slides"])):
                                valid.add(_revision_token(rev_path, ("slides", idx, "components"), orig_bytes))
                        if isinstance(parsed_orig.get("rules"), list):
                            for idx in range(len(parsed_orig["rules"])):
                                valid.add(_revision_token(rev_path, ("rules", idx), orig_bytes))
                if expected not in valid:
                    raise ValueError(_STALE)

        save_candidates(source, tool, originals, working, watch_unchanged=watch_unchanged)
        files = [str(p.relative_to(root)) if root else str(p) for p in working]
        return {"files": files, "results": results}
