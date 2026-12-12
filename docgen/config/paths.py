"""Common project boundary for all local inputs and outputs."""

from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

_tracking = ContextVar("docgen_inputs", default=None)


@contextmanager
def track_inputs(source):
    paths = {source}
    token = _tracking.set(paths)
    try:
        yield paths
    finally:
        _tracking.reset(token)
        outer = _tracking.get()
        if outer is not None:
            outer.update(paths)


class ConfigLoadError(ValueError):
    """A project cannot be read or does not satisfy the complete contract."""


def resolve_project_path(root: Path, relative: Path) -> Path:
    root = root.resolve(strict=True)
    raw = (root / relative).resolve(strict=False)
    try:
        candidate = (root / relative).resolve(strict=True)
    except FileNotFoundError as error:
        inputs = _tracking.get()
        if inputs is not None and raw.is_relative_to(root):
            inputs.add(raw)
        raise ConfigLoadError(f"project file not found: {relative}") from error
    if not candidate.is_relative_to(root):
        raise ConfigLoadError(f"path is outside project root: {relative}")
    inputs = _tracking.get()
    if inputs is not None:
        inputs.add(candidate)
    return candidate


def resolve_project_output(root: Path, relative: Path) -> Path:
    root = root.resolve(strict=True)
    candidate = (root / relative).resolve(strict=False)
    if not candidate.is_relative_to(root):
        raise ConfigLoadError(f"output path is outside project root: {relative}")
    return candidate
