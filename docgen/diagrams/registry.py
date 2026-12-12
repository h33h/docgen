"""Dispatch typed chart drawers and own the complete render lifecycle."""

from collections.abc import Callable
from hashlib import sha256
from pathlib import Path
from threading import RLock
from typing import ClassVar

import matplotlib
from matplotlib.axes import Axes
from matplotlib.figure import Figure

from docgen import components
from docgen.config.resources import FigureResource
from docgen.io import atomic_save

from .base import apply_axes_options, theme

DiagramRenderer = Callable[[FigureResource, Axes], None]
# rcParams are global, including during export from an interactive session.
_RENDER_LOCK = RLock()


class DiagramRegistry:
    _renderers: ClassVar[dict[str, DiagramRenderer]] = {}

    @classmethod
    def register(cls, type_name: str):
        def decorator(renderer: DiagramRenderer):
            if type_name in cls._renderers:
                raise ValueError(f"duplicate diagram type: {type_name}")
            cls._renderers[type_name] = renderer
            return renderer

        return decorator

    @classmethod
    def types(cls) -> tuple[str, ...]:
        return tuple(sorted((*cls._renderers, *components.names("chart"))))

    @classmethod
    def render(cls, resource: FigureResource, output_dir: Path) -> Path:
        filename = sha256(resource.id.encode("utf-8")).hexdigest()
        return cls.export(resource, output_dir / f"chart-{filename}.png")

    @classmethod
    def export(cls, resource: FigureResource, target: Path) -> Path:
        renderer = cls._renderers.get(resource.type)
        if renderer is None and resource.type not in components.names("chart"):
            raise ValueError(f"unsupported diagram type: {resource.type}")
        if target.suffix.lower() not in {".png", ".svg"}:
            raise ValueError("chart export requires .png or .svg")
        options = resource.options

        def save(path: str) -> None:
            with _RENDER_LOCK, matplotlib.rc_context(theme(options)):
                # Use Figure directly, avoiding GUI state and pyplot's global figure list.
                figure = Figure(figsize=options.figsize)
                axes = figure.subplots()
                if renderer is None:
                    components.render("chart", resource, axes)
                else:
                    renderer(resource, axes)
                apply_axes_options(axes, resource)
                figure.tight_layout()
                figure.savefig(
                    path,
                    dpi=options.dpi,
                    bbox_inches="tight",
                    transparent=options.transparent,
                    facecolor="none" if options.transparent else axes.get_facecolor(),
                )

        return atomic_save(save, target)
