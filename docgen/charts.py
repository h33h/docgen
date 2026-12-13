"""Standalone chart batch export. File names never depend on resource IDs."""

from pathlib import Path

from docgen.application import find_source, load_targets
from docgen.config.charts import ChartsConfig
from docgen.config.paths import resolve_project_output, resolve_project_path
from docgen.config.resources import ImageFigure, ResourcesConfig
from docgen.io import staged_outputs
from docgen.project.files import read_json
from docgen.project.inputs import prepare


def project_charts(projects):
    """Keep the first occurrence of charts shared by linked targets."""
    charts = []
    for project in projects:
        for item in project.config.resources.figures:
            if not isinstance(item, ImageFigure) and item not in charts:
                charts.append(item)
    return charts


def chart_paths(directory: Path, count: int, format: str = "png", *, root: Path | None = None) -> list[Path]:
    if not count:
        return []
    directory = resolve_project_output(root, directory) if root is not None else directory.resolve()
    paths = [directory / f"chart-{index:03d}.{format}" for index in range(1, count + 1)]
    if root is not None:
        return [resolve_project_output(root, path) for path in paths]
    return paths


def _collect(source: Path):
    raw = read_json(source)
    if isinstance(raw, dict) and raw.get("kind") == "charts":
        # Only resolve inputs belonging to this format. Validate the entire source,
        # including unknown fields, after interpolation of numeric placeholders.
        fields = {k: v for k, v in raw.items() if k in ChartsConfig.model_fields}
        data, _ = prepare(source, fields, None)
        inputs = ChartsConfig.model_validate(raw | data)
        from docgen.components import validate_components

        resources = ResourcesConfig.model_validate(data["resources"])
        validate_components(inputs.model_copy(update={"resources": resources}))
        if any(isinstance(item, ImageFigure) for item in resources.figures):
            raise ValueError("use chart resources instead of image files in a charts project")
        figures, default = resources.figures, inputs.output
    else:
        figures = project_charts(load_targets(source, charts_only=True))
        default = Path("output/charts")
    if not figures:
        raise ValueError("no chart resources in project")
    return figures, default


_UNSUPPORTED_CHART_SUFFIXES = {".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".pdf", ".eps", ".tiff", ".tif"}


def resolve_charts_source(source: Path) -> Path:
    source = Path(source).resolve()
    if source.is_dir() and (source / "charts.json").is_file():
        return resolve_project_path(source, Path("charts.json"))
    return find_source(source)


def validate_charts(source: Path):
    source = resolve_charts_source(source)
    figures, default = _collect(source)
    chart_paths(default, len(figures), root=source.parent)
    return figures, default


def export_charts(
    source: Path,
    output: Path | None = None,
    format: str | None = None,
    *,
    no_cache: bool = False,
) -> list[Path]:
    """Export all distinct charts from a charts file, project, document or presentation."""
    from docgen.diagrams import DiagramRegistry
    from docgen.diagrams.cache import use_chart_cache

    if format is not None and format not in ("png", "svg"):
        raise ValueError("chart format must be png or svg")
    source = resolve_charts_source(source)
    charts, default = _collect(source)
    if output is not None:
        suffix = output.suffix.lower()
        if suffix in {".png", ".svg"}:
            if format is not None and suffix != f".{format}":
                raise ValueError(f"output extension {suffix} does not match format {format!r}")
            if len(charts) != 1:
                raise ValueError("a single output file requires a single chart")
            targets = [output.resolve()]
        elif suffix and (output.is_file() or suffix in _UNSUPPORTED_CHART_SUFFIXES):
            raise ValueError("chart format must be png or svg")
        else:
            targets = chart_paths(output, len(charts), format or "png")
    else:
        targets = chart_paths(default, len(charts), format or "png", root=source.parent)
    with use_chart_cache(not no_cache), staged_outputs(targets) as paths:
        for chart, path in zip(charts, paths):
            DiagramRegistry.export(chart, path)
    return targets
