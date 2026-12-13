"""Editable starter projects for independent and linked builds."""

import shutil
from pathlib import Path

from docgen.config.style_common import PROFILE_DIR

_FOLDER = Path(__file__).parent / "templates"
TEMPLATES = {
    "document": "Минимальный документ",
    "presentation": "Минимальная презентация",
    "research": "Отчёт и презентация с общими данными",
}


def copy_project(folder: Path, target: Path, *, only: str | None = None) -> Path:
    """Create an independent editable project from a trusted local directory."""
    from docgen.application import find_source, load_targets
    from docgen.plugins import validate_starter

    folder = folder.resolve(strict=True)
    if target.resolve().is_relative_to(folder):
        raise ValueError("project cannot be created inside its template")
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise ValueError(f"target directory is not empty: {target}")
    validate_starter(folder)
    load_targets(folder, tool=only)
    shutil.copytree(folder, target, dirs_exist_ok=True)
    return find_source(target, only)


def init_project(
    target: Path, kind: str = "document", template: str | None = None, *, tool: str | None = None
) -> Path:
    from docgen.application import load_targets

    choice = template or ("research" if kind == "project" else kind)
    if choice in TEMPLATES:
        if tool and choice not in templates_for(tool):
            raise ValueError(f"template {choice!r} is not available for {tool}")
    else:
        from docgen.plugins import templates

        plugin = templates().get(choice)
        if plugin is None:
            raise ValueError(f"unknown template: {choice}")
        return copy_project(plugin, target, only=tool)
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise ValueError(f"target directory is not empty: {target}")

    (target / "assets").mkdir(parents=True, exist_ok=True)
    (target / "styles").mkdir(exist_ok=True)
    if choice == "research":
        base = _FOLDER / choice
        for path in base.rglob("*"):
            if path.is_file() and path.suffix in {".json", ".csv", ".md"}:
                dest = target / path.relative_to(base)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, dest)
        source = target / "project.json"
        profiles = ("document", "presentation")
    else:
        source = target / f"{choice}.json"
        shutil.copyfile(_FOLDER / source.name, source)
        profiles = (choice,)
        if choice == "document":
            (target / "content").mkdir(exist_ok=True)

    for name in profiles:
        shutil.copyfile(PROFILE_DIR / f"{name}.json", target / "styles" / f"{name}.json")
    load_targets(source, tool=tool)
    return source


def templates_for(tool: str | None = None) -> dict[str, str]:
    """The paired starter can be opened by either standalone renderer."""
    return {key: title for key, title in TEMPLATES.items() if not tool or key in {tool, "research"}}
