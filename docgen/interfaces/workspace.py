"""Operations shared by the terminal and desktop project managers."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from docgen.application import build_loaded, find_source, generate, load_targets
from docgen.checks import Issue, check
from docgen.config.loader import LoadedProject
from docgen.config.paths import resolve_project_output, resolve_project_path
from docgen.config.project import BuildOptions
from docgen.io import staged_outputs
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
    "typography_fix": "Типографика",
    "fix_tables": "Таблицы PDF",
    "speech": "Речь доклада",
}
ERRORS = (OSError, ValueError, RuntimeError, ImportError)
EXTRAS = {
    "html": "HTML для просмотра",
    "charts": "Графики PNG",
    "report": "Отчёт о проверке",
    "pdf": "Экспорт в PDF",
    "speech": "Речь доклада (DOCX)",
    "manifest": "Манифест релиза (JSON)",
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
    profile_badge = f"   Профиль {project.active_profile}" if project.active_profile else ""
    return f"{result}   Таблиц {len(resources.tables)}   Рисунков {len(resources.figures)}{profile_badge}"


def _entries(project: LoadedProject):
    config = project.config
    items = config.sections if config.kind == "document" else config.slides
    for index, item in enumerate(items, 1):
        title = getattr(item, "title", None)
        if item.type == "title":
            title = title or config.title
        label = title or getattr(item, "role", None) or item.type
        yield f"{index}  {str(label).splitlines()[0] or item.type}"


def _discover_profiles(source: Path, projects: list[LoadedProject]) -> dict[str, str]:
    names: list[str] = []
    try:
        raw = read_json(source)
        if isinstance(raw, dict) and isinstance(raw.get("profiles"), dict):
            for key in raw["profiles"]:
                if isinstance(key, str) and key not in names:
                    names.append(key)
    except Exception:
        pass
    if projects:
        shared = set(projects[0].config.profiles)
        for project in projects[1:]:
            shared &= set(project.config.profiles)
        for key in projects[0].config.profiles:
            if key in shared and key not in names:
                names.append(key)
    result = {"": "Профиль · по умолчанию"}
    for key in names:
        result[key] = f"Профиль · {key}"
    return result


class Workspace:
    """Keep the last valid selection after a failed open, edit or build."""

    def __init__(self, tool: str | None = None):
        self.tool = tool
        self.source: Path | None = None
        self.projects: list[LoadedProject] = []
        self.previews: list[Path] = []
        self.last_issues: list[Issue] = []
        self.profile: str | None = None
        self._profiles: dict[str, str] = {"": "Профиль · по умолчанию"}
        self.templates = templates_for(tool)

    @property
    def profiles(self) -> dict[str, str]:
        return dict(self._profiles)

    def _build_options(self) -> BuildOptions | None:
        return BuildOptions(profile=self.profile) if self.profile else None

    @property
    def targets(self) -> dict[str, str]:
        result: dict[str, str] = {}
        if len(self.projects) > 1:
            custom = any(p.name not in (None, p.config.kind) for p in self.projects)
            result["all"] = "Все цели" if custom else TARGETS["all"]
        for project in self.projects:
            key = project.target_name
            if key in TARGETS and project.name in (None, project.config.kind):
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

    def open(self, path: Path, *, keep_profile: bool = False):
        source = find_source(path.expanduser(), self.tool)
        base_projects = load_targets(source, tool=self.tool)
        discovered = _discover_profiles(source, base_projects)
        active = self.profile if (keep_profile and self.profile in discovered) else None
        projects = (
            load_targets(source, tool=self.tool, options=BuildOptions(profile=active))
            if active
            else base_projects
        )
        self.source, self.projects = source, projects
        self._profiles = discovered
        self.profile = active
        self.previews = []
        self.last_issues = []
        return [f"Открыт проект  {source}"]

    def set_profile(self, profile: str | None) -> list[str]:
        if not self.source:
            raise ValueError("Сначала откройте или создайте проект")
        chosen = profile or None
        if chosen is not None and chosen not in self._profiles:
            raise ValueError(f"Неизвестный профиль  {chosen}")
        options = BuildOptions(profile=chosen) if chosen else None
        projects = load_targets(self.source, tool=self.tool, options=options)
        self.profile = chosen
        self.projects = projects
        self.last_issues = []
        return [f"Профиль  {chosen or 'по умолчанию'}"]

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

    def _reload_selected(self, only: str | None, options: BuildOptions | None) -> list[LoadedProject]:
        projects = load_targets(self.source, only, tool=self.tool, options=options)
        if only:
            by_name = {p.target_name: p for p in projects}
            self.projects = [by_name.get(p.target_name, p) for p in self.projects]
        else:
            self.projects = projects
        return projects

    def _format_issues(self, issues: list[Issue], fixed: list[Path] | None = None) -> list[str]:
        self.last_issues = list(issues)
        errors = sum(i.severity == "error" for i in issues)
        lines = [f"Исправлено  {path}" for path in (fixed or ())]
        lines.extend(
            f"{'×' if i.severity == 'error' else '!'}  {Path(i.source).name} · {i.path}   {i.message}"
            for i in issues
        )
        lines.append(f"Ошибок {errors}   Предупреждений {len(issues) - errors}")
        return lines

    def perform(
        self, action: str, target: str | None = None, extras: tuple[str, ...] = (), engine: str | None = None
    ) -> list[str]:
        only = self._only(target)
        options = self._build_options()
        projects = self._reload_selected(only, options)
        if action == "build":
            self.last_issues = []
            flags = {key: True for key in extras if key in EXTRAS and key != "manifest"}
            if "manifest" in extras:
                flags["release_manifest"] = True
            paths = build_loaded(projects, engine=engine, **flags)
            self.previews = [path for path in paths if path.suffix == ".html"]
            return [f"Собрано  {path}" for path in paths]
        if action == "validate":
            self.previews = []
            self.last_issues = []
            return [f"Конфигурация корректна  {p.source.name}" for p in projects]
        if action == "check":
            self.previews = []
            issues = [i for p in projects for i in check(p)]
            return self._format_issues(issues)
        if action == "typography_fix":
            from docgen.checks.spacing import fix_spacing

            self.previews = []
            fixed = list(fix_spacing(projects, typography=True))
            if fixed:
                projects = self._reload_selected(only, options)
            issues = [i for p in projects for i in check(p, typography=True)]
            return self._format_issues(issues, fixed)
        if action == "fix_tables":
            from docgen.checks.tables import fix_tables

            self.previews = []
            fixed = list(fix_tables(self.source, projects, engine=engine, only=only, tool=self.tool, options=options))
            if fixed:
                projects = self._reload_selected(only, options)
            issues = [i for p in projects for i in check(p)]
            return self._format_issues(issues, fixed)
        if action == "speech":
            from docgen.speech import speech_document_project

            self.previews = []
            self.last_issues = []
            presentations = [p for p in projects if p.config.kind == "presentation"]
            if not presentations:
                raise ValueError("Экспорт речи требует цель-презентацию.")
            documents = {p.source: p for p in self.projects if p.config.kind == "document"}
            items = []
            for p in presentations:
                out = p.output_path()
                speech_docx = resolve_project_output(p.root, out.with_name(f"{out.stem}-speech.docx"))
                items.append((speech_document_project(p, speech_docx, documents=documents), speech_docx))
            targets_out = [dest for _, dest in items]
            if len(items) == 1:
                generate(items[0][0], targets_out[0])
            else:
                with staged_outputs(targets_out) as staged:
                    for (speech_proj, _), dest in zip(items, staged):
                        generate(speech_proj, dest)
            return [f"Речь доклада  {path}" for path in targets_out]
        if action == "preview":
            from docgen.export import preview_targets

            self.last_issues = []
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
