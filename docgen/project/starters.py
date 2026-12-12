"""Editable starter projects for independent and linked builds."""

import json
import shutil
from pathlib import Path

from pydantic import Field, TypeAdapter

from docgen.config.common import ProjectKind, StrictModel
from docgen.config.document_style import DocumentStyleProfile
from docgen.config.loader import load_project
from docgen.config.presentation_style import PresentationStyleProfile
from docgen.project.files import read_json


class Starter(StrictModel):
    title: str
    layers: list[str] = Field(min_length=1)
    omit: list[str] = Field(default_factory=list)


_FOLDER = Path(__file__).parent / "templates"
_CATALOG = TypeAdapter(dict[str, Starter]).validate_python(read_json(_FOLDER / "catalog.json"))
TEMPLATES = {
    "document": "Минимальный документ",
    "presentation": "Минимальная презентация",
    **{key: starter.title for key, starter in _CATALOG.items()},
}


def _copy_starter(starter: Starter, target: Path):
    for folder in starter.layers:
        base = _FOLDER / folder
        if not base.is_dir() or base.parent != _FOLDER:
            raise ValueError(f"unknown template layer: {folder}")
        for path in base.rglob("*"):
            name = path.relative_to(base)
            if (
                path.is_file()
                and name.as_posix() not in starter.omit
                and path.suffix in {".json", ".csv", ".md"}
            ):
                (target / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target / name)


def copy_project(folder: Path, target: Path) -> Path:
    """Create an independent editable project from a trusted local directory."""
    from docgen.application import find_source, load_targets
    from docgen.plugins import validate_starter

    folder = folder.resolve(strict=True)
    if target.resolve().is_relative_to(folder):
        raise ValueError("project cannot be created inside its template")
    if target.exists() and any(target.iterdir()):
        raise ValueError(f"target directory is not empty: {target}")
    validate_starter(folder)
    load_targets(folder)
    shutil.copytree(folder, target, dirs_exist_ok=True)
    return find_source(target)


DOCUMENT_TEMPLATE = {
    "kind": "document",
    "style_profile": "styles/document.json",
    "metadata": {"title": "New document"},
    "sections": [
        {
            "type": "content",
            "content": [{"type": "paragraph", "text": "Start writing here."}],
        }
    ],
}

PRESENTATION_TEMPLATE = {
    "kind": "presentation",
    "style_profile": "styles/presentation.json",
    "title": "New presentation",
    "slides": [
        {"type": "title"},
        {"type": "text", "title": "Overview", "text": "Start writing here."},
    ],
}


def init_project(target: Path, kind: str = "document", template: str | None = None) -> Path:
    choice = template or ("research" if kind == "project" else kind)
    plugin = None
    if choice not in TEMPLATES:
        from docgen.plugins import templates

        plugin = templates().get(choice)
        if plugin is None:
            raise ValueError(f"unknown template: {choice}")
    if target.exists() and any(target.iterdir()):
        raise ValueError(f"target directory is not empty: {target}")
    if plugin:
        return copy_project(plugin, target)
    target.mkdir(parents=True, exist_ok=True)
    (target / "assets").mkdir(exist_ok=True)

    if choice in _CATALOG:
        from docgen.application import load_targets

        _copy_starter(_CATALOG[choice], target)
        source = target / "project.json"
        load_targets(source)
        return source

    if choice == ProjectKind.PRESENTATION:
        filename = "presentation.json"
        template = PRESENTATION_TEMPLATE
        profile = PresentationStyleProfile(kind="presentation_style")
    else:
        filename = "document.json"
        template = DOCUMENT_TEMPLATE
        profile = DocumentStyleProfile(kind="document_style")
        (target / "content").mkdir(exist_ok=True)

    source = target / filename
    (target / "styles").mkdir(exist_ok=True)
    profile_path = target / template["style_profile"]
    profile_path.write_text(
        json.dumps(profile.model_dump(mode="json", exclude_none=True), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    source.write_text(
        json.dumps(template, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    load_project(source)
    return source


def templates_for(tool: str | None = None) -> dict[str, str]:
    """The paired starters can be opened by either standalone renderer."""
    return {key: title for key, title in TEMPLATES.items() if not tool or key == tool or key in _CATALOG}
