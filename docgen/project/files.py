"""JSON reads, composable defaults and project-local include chains."""

import json
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from docgen.config.paths import ConfigLoadError, resolve_project_path

_proposal: ContextVar[dict[Path, str] | None] = ContextVar("docgen_proposal", default=None)


@contextmanager
def proposed_files(mapping: dict[Path, str]):
    """Validate one or more unsaved edits in this task through the normal project loader."""
    current = _proposal.get() or {}
    merged = {**current, **mapping}
    token = _proposal.set(merged)
    try:
        yield
    finally:
        _proposal.reset(token)


@contextmanager
def proposed_json(path: Path, text: str):
    """Validate a single unsaved edit in this task through the normal project loader."""
    with proposed_files({path: text}):
        yield


def read_text(path: Path) -> str:
    candidates = _proposal.get()
    if candidates is not None and path in candidates:
        return candidates[path]
    return path.read_text(encoding="utf-8")


def _reject_constant(token: str):
    raise ValueError(f"invalid JSON constant: {token}")


def read_json(path: Path) -> Any:
    try:
        return json.loads(read_text(path), parse_constant=_reject_constant)
    except FileNotFoundError as error:
        raise ConfigLoadError(f"configuration file not found: {path}") from error
    except UnicodeDecodeError as error:
        raise ConfigLoadError(f"configuration is not UTF-8: {path}") from error
    except json.JSONDecodeError as error:
        raise ConfigLoadError(
            f"invalid JSON in {path}: line {error.lineno}, column {error.colno}: {error.msg}"
        ) from error
    except ValueError as error:
        raise ConfigLoadError(f"invalid JSON in {path}: {error}") from error


def validation_error(source: Path, error: ValidationError) -> ConfigLoadError:
    lines = []
    for issue in error.errors(include_url=False):
        location = ".".join(str(part) for part in issue["loc"])
        lines.append(f"{source}: {location}: {issue['msg']}")
    return ConfigLoadError("\n".join(lines))


def _clear_opposing_spacing(result: dict, overrides: dict, *, origins: dict | None = None, prefix: str = "") -> None:
    if overrides.get("line_spacing_pt") is not None and "line_spacing" not in overrides:
        result.pop("line_spacing", None)
        if origins is not None:
            origins.pop(f"{prefix}.line_spacing" if prefix else "line_spacing", None)
    elif overrides.get("line_spacing") is not None and "line_spacing_pt" not in overrides:
        result.pop("line_spacing_pt", None)
        if origins is not None:
            origins.pop(f"{prefix}.line_spacing_pt" if prefix else "line_spacing_pt", None)
        if "line_spacing_rule" not in overrides:
            result.pop("line_spacing_rule", None)
            if origins is not None:
                origins.pop(f"{prefix}.line_spacing_rule" if prefix else "line_spacing_rule", None)
    elif (
        "line_spacing_pt" in overrides
        and overrides["line_spacing_pt"] is None
        and "line_spacing_rule" not in overrides
    ):
        result.pop("line_spacing_rule", None)
        if origins is not None:
            origins.pop(f"{prefix}.line_spacing_rule" if prefix else "line_spacing_rule", None)


def merge(base: dict, overrides: dict, *, origins: dict | None = None, prefix: str = "") -> dict:
    result = base.copy()
    _clear_opposing_spacing(result, overrides, origins=origins, prefix=prefix)
    for key, value in overrides.items():
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            value = merge(base[key], value, origins=origins, prefix=path)
        result[key] = value
    return result


def _attribute(fields, source, origins, prefix=""):
    for name, value in fields.items():
        if name == "$schema":
            continue
        path = f"{prefix}.{name}" if prefix else name
        if isinstance(value, dict):
            _attribute(value, source, origins, path)
        else:
            origins[path] = source


def inherit(root: Path, obj: dict, key: str, stack: tuple[Path, ...], *, origins=None, typed=True) -> dict:
    if not isinstance(obj, dict):
        raise ConfigLoadError(f"{stack[-1]}: configuration root must be an object")
    if key not in obj:
        if origins is not None:
            _attribute(obj, str(stack[-1].relative_to(root)), origins)
        return obj
    if not isinstance(obj[key], str):
        raise ConfigLoadError(f"{stack[-1]}: {key} must name a project file")
    path = resolve_project_path(root, Path(obj[key]))
    if path in stack or len(stack) >= 32:
        raise ConfigLoadError(f"{key} cycle or excessive depth: {path}")
    base = inherit(root, read_json(path), key, (*stack, path), origins=origins, typed=typed)
    if typed and ("kind" not in obj or base.get("kind") != obj["kind"]):
        raise ConfigLoadError(f"{key} kind mismatch: {path}")
    local = {field: value for field, value in obj.items() if field != key}
    if origins is not None:
        _attribute(local, str(stack[-1].relative_to(root)), origins)
    return merge(base, local, origins=origins)
