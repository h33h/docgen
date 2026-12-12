"""Build and validate independent inputs or a manifest without depending on the CLI."""

from dataclasses import replace
from pathlib import Path

from pydantic import ValidationError

from docgen.config.loader import LoadedProject, load_project
from docgen.config.paths import (
    ConfigLoadError,
    resolve_project_output,
    resolve_project_path,
)
from docgen.config.project import Workspace
from docgen.io import staged_outputs
from docgen.project.files import read_json, validation_error


def find_source(source: Path, only: str | None = None) -> Path:
    source = Path(source).resolve()
    if not source.is_dir():
        return source
    if (source / "project.json").is_file():
        return resolve_project_path(source, Path("project.json"))
    names = [only] if only else ["document", "presentation"]
    options = [source / f"{name}.json" for name in names if (source / f"{name}.json").is_file()]
    if len(options) != 1:
        raise ConfigLoadError("pass a config file or create project.json to select targets")
    return resolve_project_path(source, options[0])


def load_targets(source: Path, only: str | None = None, *, charts_only=False) -> list[LoadedProject]:
    source = find_source(source, only)
    raw = read_json(source)
    if isinstance(raw, dict) and raw.get("kind") == "project":
        try:
            workspace = Workspace.model_validate(raw)
        except ValidationError as error:
            raise validation_error(source, error) from error
        result = []
        for kind in ("document", "presentation"):
            name = getattr(workspace, kind)
            if name is None or (only and only != kind):
                continue
            loaded = load_project(resolve_project_path(source.parent, name), charts_only=charts_only)
            if loaded.config.kind != kind:
                raise ConfigLoadError(f"{name} must have kind {kind!r}")
            result.append(replace(loaded, exports=frozenset(workspace.exports)))
        if not result:
            raise ConfigLoadError(f"project has no {only} target")
        return result
    project = load_project(source, charts_only=charts_only)
    if only and only != project.config.kind:
        raise ConfigLoadError(f"expected a {only} project")
    return [project]


def generate(project: LoadedProject, target: Path):
    if project.config.kind == "document":
        try:
            from .document import DocumentGenerator
        except ModuleNotFoundError as error:
            if error.name in {"docx", "docgen.document"}:
                raise ImportError(
                    "DOCX generation requires python-docx; install docgen[document], docgen[all], or docgen-doc"
                ) from error
            raise

        return DocumentGenerator(project).generate(target)
    try:
        from .presentation import PresentationGenerator
    except ModuleNotFoundError as error:
        if error.name in {"pptx", "docgen.presentation"}:
            raise ImportError(
                "PPTX generation requires python-pptx; install docgen[presentation], docgen[all], or docgen-slides"
            ) from error
        raise

    return PresentationGenerator(project).generate(target)


def build(
    source: Path,
    only: str | None = None,
    output: Path | None = None,
    *,
    pdf=False,
    html=False,
    report=False,
    charts=False,
    engine=None,
) -> list[Path]:
    projects = load_targets(source, only)
    return build_loaded(projects, output, pdf=pdf, html=html, report=report, charts=charts, engine=engine)


def build_loaded(projects, output=None, *, pdf=False, html=False, report=False, charts=False, engine=None):
    if not projects:
        raise ValueError("no targets to build")
    exports = frozenset().union(*(p.exports for p in projects))
    pdf = pdf or "pdf" in exports
    html = html or "html" in exports
    report = report or "report" in exports
    charts = charts or "charts" in exports
    if output and len(projects) > 1:
        raise ValueError("select --only document or --only presentation when using -o")
    targets = [p.output_path(output) for p in projects]
    if any(p.config.base_template in targets for p in projects):
        raise ValueError("base_template cannot also be the output")
    if pdf or html or report or charts:
        return _build_extras(projects, targets, pdf, html, report, charts, engine)
    if len(projects) == 1:
        return [generate(projects[0], targets[0])]
    with staged_outputs(targets) as paths:
        for project, path in zip(projects, paths):
            generate(project, path)
    return targets


def _build_extras(projects, targets, pdf, html, report, charts, engine):
    from .checks import check
    from .checks.layout import layout_issues
    from .export import render_html, report_html
    from .pdf import resolve

    outputs = list(targets)
    renderers = {p.source: resolve(p.config.output.suffix.lower(), engine) for p in projects} if pdf else {}
    derived = {}
    for p, path in zip(projects, targets):
        for enabled, suffix in ((pdf, ".pdf"), (html, ".html")):
            if enabled:
                extra = path.with_suffix(suffix)
                if path == resolve_project_output(p.root, p.config.output):
                    extra = resolve_project_output(p.root, extra)
                derived[path, suffix] = extra
                outputs.append(extra)
    root = targets[0].parent
    configured_first = targets[0] == resolve_project_output(projects[0].root, projects[0].config.output)
    boundary = projects[0].root if configured_first else None
    charts_to_write = []
    if charts:
        from .charts import chart_paths, project_charts

        charts_to_write = project_charts(projects)
        chart_targets = chart_paths(root / "charts", len(charts_to_write), root=boundary)
        outputs.extend(chart_targets)
    if report:
        report_path = root / "validation-report.html"
        outputs.append(
            resolve_project_output(boundary, report_path)
            if boundary is not None
            else report_path.resolve(strict=False)
        )
    with staged_outputs(outputs) as paths:
        staged = dict(zip(outputs, paths))
        pages = {}
        issues = []
        for project, output in zip(projects, targets):
            generate(project, staged[output])
            if html:
                staged[derived[output, ".html"]].write_text(render_html(project), encoding="utf-8")
            if report:
                issues.extend(check(project))
            if pdf:
                renderer = renderers[project.source]
                text = renderer.convert(staged[output], staged[derived[output, ".pdf"]])
                pages[project.source] = len(text)
                if report:
                    issues.extend(layout_issues(project, text, renderer=renderer))
        if charts_to_write:
            from .diagrams import DiagramRegistry

            for item, path in zip(charts_to_write, chart_targets):
                DiagramRegistry.export(item, staged[path])
        if report:
            labels = {source: renderer.label for source, renderer in renderers.items()}
            staged[outputs[-1]].write_text(report_html(issues, projects, pages, labels), encoding="utf-8")
    return outputs
