"""Opt-in installed entry points. Project files cannot enable executable code."""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from importlib import metadata
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from docgen.checks import Issue
    from docgen.config.loader import LoadedProject

_GROUPS = {f"docgen.{name}": name for name in ("checks", "templates", "sections", "blocks", "slides", "charts")}


def _canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _entries(group: str | None = None):
    enabled = {
        _canonical(name.strip()) for name in os.environ.get("DOCGEN_PLUGINS", "").split(",") if name.strip()
    }
    seen = set()
    for package in sorted(enabled):
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", package):
            raise ValueError(f"invalid distribution in DOCGEN_PLUGINS: {package!r}")
        try:
            distribution = metadata.distribution(package)
        except metadata.PackageNotFoundError:
            continue
        dist_name = distribution.metadata["Name"]
        if not dist_name or _canonical(dist_name) != package:
            continue
        for entry in distribution.entry_points:
            if entry.group not in _GROUPS or (group and entry.group != group):
                continue
            key = entry.group, entry.name
            if key in seen:
                raise ValueError(f"duplicate {entry.group} entry point {entry.name!r}")
            seen.add(key)
            yield distribution, entry


def describe() -> list[dict[str, str]]:
    """Read enabled registration metadata without importing any plugin."""
    return [
        {
            "distribution": dist.metadata["Name"] or "",
            "version": dist.version,
            "kind": _GROUPS[entry.group],
            "name": entry.name,
            "value": entry.value,
        }
        for dist, entry in _entries()
    ]


def run_checks(project: LoadedProject) -> Iterator[Issue]:
    """Invoke trusted checks in distribution order and validate all reported issues."""
    from docgen.checks import Issue

    for _, entry in _entries("docgen.checks"):
        try:
            for issue in entry.load()(project):
                yield Issue.model_validate(issue)
        except Exception as error:
            raise ValueError(f"check plugin {entry.name!r} failed: {error}") from error


def _load_template_entry(entry) -> tuple[Path, str | None]:
    raw = entry.load()()
    description: str | None = None
    if isinstance(raw, tuple) and len(raw) == 2:
        raw_path, desc = raw
        if not isinstance(desc, str) or not desc.strip():
            raise ValueError("template description must be a non-empty string")
        description = desc.strip()
    elif isinstance(raw, dict):
        if "path" not in raw or set(raw) - {"path", "description"}:
            raise ValueError("template descriptor dict supports only 'path' and optional 'description'")
        raw_path = raw["path"]
        desc = raw.get("description")
        if desc is not None:
            if not isinstance(desc, str) or not desc.strip():
                raise ValueError("template description must be a non-empty string")
            description = desc.strip()
    else:
        raw_path = raw
    folder = Path(raw_path).resolve(strict=True)
    validate_starter(folder)
    return folder, description


def template_catalog() -> dict[str, tuple[Path, str]]:
    """Load allowlisted starter directories and human-readable descriptions."""
    result: dict[str, tuple[Path, str]] = {}
    from docgen.project.starters import TEMPLATES

    for dist, entry in _entries("docgen.templates"):
        if entry.name in TEMPLATES:
            raise ValueError(f"duplicate built-in template: {entry.name}")
        try:
            folder, description = _load_template_entry(entry)
            label = description or f"{dist.metadata['Name']} ({entry.name})"
            result[entry.name] = (folder, label)
        except Exception as error:
            raise ValueError(f"template plugin {entry.name!r} failed: {error}") from error
    return result


def templates() -> dict[str, Path]:
    """Load starter directories suitable for copying into a fresh user project."""
    return {name: folder for name, (folder, _) in template_catalog().items()}


def validate_starter(folder: Path):
    if not folder.is_dir():
        raise ValueError("expected a template directory")
    for path in folder.rglob("*"):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError(f"template contains a link or special file: {path}")
