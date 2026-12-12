"""Public component contract for installed, explicitly trusted extensions.

The package entry point is a factory that receives the category's Pydantic base.
This keeps plugin modules independent of optional Office libraries during discovery.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Generic, TypeVar

from .config.common import StrictModel

API_VERSION = 1
Model = TypeVar("Model", bound=StrictModel)


@dataclass(frozen=True)
class Component(Generic[Model]):
    """A typed Office or chart renderer. Preview callbacks return plain text."""

    model: type[Model]
    render: Callable[[Model, Any], Any]
    preview: Callable[[Model], str] | None = None
    validate: Callable[[Model, Any], None] | None = None
    api_version: int = API_VERSION
