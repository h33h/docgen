"""Standalone chart batch export. File names never depend on resource IDs."""

from pathlib import Path

from docgen.application import find_source, load_targets
from docgen.config.charts import ChartsConfig
from docgen.config.paths import resolve_project_output, resolve_project_path
from docgen.config.resources import ImageFigure, ResourcesConfig
from docgen.diagrams import DiagramRegistry
from docgen.io import staged_outputs
from docgen.project.files import read_json
from docgen.project.inputs import prepare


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
        return resources.figures, inputs.output

    # A linked presentation often shares its chart resources with the document.
    charts = []
    for project in load_targets(source, charts_only=True):
        for item in project.config.resources.figures:
            if not isinstance(item, ImageFigure) and item not in charts:
                charts.append(item)
    return charts, Path("output/charts")


def validate_charts(source: Path):
    figures, default = _collect(source)
    if not figures:
        raise ValueError("no chart resources in project")
    directory = resolve_project_output(source.parent, default)
    for index in range(1, len(figures) + 1):
        resolve_project_output(source.parent, directory / f"chart-{index:03d}.png")
    return figures, default


def export_charts(source: Path, output: Path | None = None, format: str = "png") -> list[Path]:
    """Export all distinct charts from a charts file, project, document or presentation."""
    if format not in ("png", "svg"):
        raise ValueError("chart format must be png or svg")
    source = source.resolve()
    if source.is_dir() and (source / "charts.json").is_file():
        source = resolve_project_path(source, Path("charts.json"))
    else:
        source = find_source(source)
    charts, default = validate_charts(source) if output is None else _collect(source)
    if not charts:
        raise ValueError("no chart resources in project")
    if output and output.suffix.lower() in {".png", ".svg"}:
        if len(charts) != 1:
            raise ValueError("a single output file requires a single chart")
        targets = [output.resolve()]
    else:
        directory = output.resolve() if output else resolve_project_output(source.parent, default)
        targets = [directory / f"chart-{index:03d}.{format}" for index in range(1, len(charts) + 1)]
        if not output:
            targets = [resolve_project_output(source.parent, file) for file in targets]
    with staged_outputs(targets) as paths:
        for chart, path in zip(charts, paths):
            DiagramRegistry.export(chart, path)
    return targets
