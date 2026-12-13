"""Operations shared by the terminal and desktop project managers."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from docgen.application import build_loaded, find_source, load_targets
from docgen.checks import check
from docgen.config.loader import LoadedProject
from docgen.config.paths import resolve_project_path
from docgen.project.files import inherit, read_json
from docgen.project.starters import init_project, templates_for

from .editing import Collection, Subject, json_text, save_candidate

TARGETS = {"all": "Оба формата", "document": "Документ · DOCX", "presentation": "Презентация · PPTX"}
ACTIONS = {
    "build": "Собрать",
    "check": "Проверить",
    "preview": "Просмотр",
    "validate": "Валидация",
    "variables": "Переменные",
    "style_profile": "Оформление",
}
ERRORS = (OSError, ValueError, RuntimeError, ImportError)
EXTRAS = {
    "html": "HTML для просмотра",
    "charts": "Графики PNG",
    "report": "Отчёт о проверке",
    "pdf": "Экспорт в PDF",
    "speech": "Речь доклада (DOCX)",
}
PDF_ENGINES = {
    "default": "PDF · по умолчанию",
    "auto": "PDF · автоматический выбор",
    "microsoft": "PDF · Microsoft Office",
    "libreoffice": "PDF · LibreOffice",
}


@dataclass(frozen=True)
class Edit:
    path: Path
    text: str
    original: bytes
    inline: str | None
    source: Path
    tool: str | None

    def save(self, text: str):
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("Нужен JSON-объект")
        if self.inline:
            data = {**json.loads(self.original), self.inline: data}
        save_candidate(self.source, self.tool, self.path, self.original, json_text(data))


def _summary(project: LoadedProject):
    config = project.config
    prefix = (
        f"{project.name} · "
        if project.name and project.name not in ("document", "presentation")
        else ""
    )
    if config.kind == "document":
        result = f"{prefix}DOCX   Разделов {len(config.sections)}   Источников {len(config.references)}"
    else:
        duration = sum(s.duration_seconds or 0 for s in config.slides)
        result = f"{prefix}PPTX   Слайдов {len(config.slides)}"
        if duration:
            result += f"   Время {duration // 60}:{duration % 60:02}"
    resources = config.resources
    return f"{result}   Таблиц {len(resources.tables)}   Рисунков {len(resources.figures)}"


def _entries(project: LoadedProject):
    config = project.config
    items = config.sections if config.kind == "document" else config.slides
    for index, item in enumerate(items, 1):
        title = getattr(item, "title", None)
        if item.type == "title":
            title = title or config.title
        label = title or getattr(item, "role", None) or item.type
        yield f"{index}  {str(label).splitlines()[0] or item.type}"


class Workspace:
    """Keep the last valid selection after a failed open, edit or build."""

    def __init__(self, tool: str | None = None):
        self.tool = tool
        self.source: Path | None = None
        self.projects: list[LoadedProject] = []
        self.previews: list[Path] = []
        self.templates = templates_for(tool)

    @property
    def targets(self) -> dict[str, str]:
        result: dict[str, str] = {}
        if len(self.projects) > 1:
            custom = any(p.name not in (None, "document", "presentation") for p in self.projects)
            result["all"] = "Все цели" if custom else TARGETS["all"]
        for project in self.projects:
            key = project.target_name
            if key in TARGETS and project.name in (None, "document", "presentation"):
                result[key] = TARGETS[key]
            else:
                fmt = "DOCX" if project.config.kind == "document" else "PPTX"
                result[key] = f"{key} · {fmt}"
        return result

    @property
    def summary(self) -> str:
        return "\n".join(_summary(p) for p in self.projects)

    def structure(self):
        for project in self.projects:
            yield project.target_name, project.source.name, list(_entries(project))

    def open(self, path: Path):
        source = find_source(path.expanduser(), self.tool)
        projects = load_targets(source, tool=self.tool)
        self.source, self.projects = source, projects
        self.previews = []
        return [f"Открыт проект  {source}"]

    def create(self, directory: Path, template: str):
        if template not in self.templates:
            raise ValueError(f"Недоступный шаблон  {template}")
        kind = template if template in ("document", "presentation") else "project"
        source = init_project(directory.expanduser(), kind, template)
        return self.open(source)

    def _only(self, target: str | None):
        if not self.source:
            raise ValueError("Сначала откройте или создайте проект")
        if target and target not in self.targets:
            raise ValueError(f"Недоступный формат  {target}")
        return None if target in (None, "all") else target

    def perform(
        self, action: str, target: str | None = None, extras: tuple[str, ...] = (), engine: str | None = None
    ) -> list[str]:
        only = self._only(target)
        projects = load_targets(self.source, only, tool=self.tool)
        if only:
            by_name = {p.target_name: p for p in projects}
            self.projects = [by_name.get(p.target_name, p) for p in self.projects]
        else:
            self.projects = projects
        if action == "build":
            paths = build_loaded(projects, engine=engine, **{key: True for key in extras if key in EXTRAS})
            self.previews = [path for path in paths if path.suffix == ".html"]
            return [f"Собрано  {path}" for path in paths]
        if action == "validate":
            self.previews = []
            return [f"Конфигурация корректна  {p.source.name}" for p in projects]
        if action == "check":
            self.previews = []
            issues = [i for p in projects for i in check(p)]
            errors = sum(i.severity == "error" for i in issues)
            lines = [
                f"{'×' if i.severity == 'error' else '!'}  {Path(i.source).name} · {i.path}   {i.message}"
                for i in issues
            ]
            return [*lines, f"Ошибок {errors}   Предупреждений {len(issues) - errors}"]
        if action == "preview":
            from docgen.export import preview_targets

            self.previews = preview_targets(projects)
            return [f"HTML  {path}" for path in self.previews]
        raise ValueError(f"Неизвестное действие  {action}")

    def edit(self, field: str, target: str | None = None) -> Edit:
        if field not in {"variables", "style_profile"}:
            raise ValueError(f"Недоступное поле  {field}")
        project = load_targets(self.source, self._only(target), tool=self.tool)[0]
        source = project.source
        root = project.root
        raw = read_json(source)
        resolved = inherit(root, raw, "template", (source,))
        default = {} if field == "variables" else {"kind": f"{project.config.kind}_style"}
        value = resolved.get(field, default)
        if isinstance(value, str):
            path = resolve_project_path(root, Path(value))
            original = path.read_bytes()
            return Edit(path, original.decode("utf-8"), original, None, self.source, self.tool)
        return Edit(source, json_text(value), source.read_bytes(), field, self.source, self.tool)

    def collection(self, subject: Subject, target=None, parent=None) -> Collection:
        self._only(target)
        return Collection.open(self.source, subject, target, parent, tool=self.tool)
