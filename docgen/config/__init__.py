"""Typed configuration contracts for docgen projects."""

from .common import Alignment, ProjectKind, StrictModel
from .document_style import DocumentStyleProfile
from .presentation_style import PresentationStyleProfile

__all__ = [
    "Alignment",
    "ConfigLoadError",
    "LoadedProject",
    "ProjectKind",
    "StrictModel",
    "load_project",
    "DocumentStyleProfile",
    "PresentationStyleProfile",
]


def __getattr__(name):
    if name in {"ConfigLoadError", "LoadedProject", "load_project"}:
        from . import loader
        return getattr(loader, name)
    raise AttributeError(name)
