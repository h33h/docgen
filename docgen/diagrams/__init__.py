"""Registered chart renderers."""

from . import analysis as _analysis  # noqa: F401
from . import bar as _bar  # noqa: F401
from . import mermaid_diagrams as _mermaid_diagrams  # noqa: F401
from . import pie as _pie  # noqa: F401
from . import statistical as _statistical  # noqa: F401
from . import structure as _structure  # noqa: F401
from .registry import DiagramRegistry

__all__ = ["DiagramRegistry"]
